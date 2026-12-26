"""Contract v1 PII Vault client (built-in Task 5 mock + HTTP adapter for live Task 5 service)."""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.auth import StaffPrincipal, StaffRole
from app.core.errors import AppError
from app.db.models import VaultAuditRecord, VaultMockRecord


def normalize_phone(raw_phone: str) -> str:
    """Normalize Chinese mobile number by stripping whitespace, hyphens, dots, and +86 prefix."""
    cleaned = re.sub(r"[\s\-\.\(\)]", "", raw_phone.strip())
    if cleaned.startswith("+86"):
        cleaned = cleaned[3:]
    elif cleaned.startswith("86") and len(cleaned) == 13:
        cleaned = cleaned[2:]
    return cleaned


def mask_pii(pii_type: str, value: str) -> str:
    """Apply Shared Contract v1 masking rules (phone: 138****8000, name: 王**)."""
    val = value.strip()
    if pii_type == "phone":
        digits = normalize_phone(val)
        if len(digits) >= 7:
            return f"{digits[:3]}****{digits[-4:]}"
        if len(digits) >= 4:
            return f"{digits[:2]}****{digits[-2:]}"
        return "****"
    if pii_type == "name":
        if not val:
            return "**"
        return f"{val[0]}**"
    if len(val) <= 4:
        return "****"
    return f"{val[:2]}****{val[-2:]}"


@dataclass(frozen=True)
class TokenizeResult:
    token: str
    pii_type: str
    masked: str


@dataclass(frozen=True)
class DetokenizeResult:
    token: str
    pii_type: str
    value: str
    masked: str
    audit_id: str


class VaultClient:
    """Dual-mode Task 5 Vault integration: deterministic local mock or remote HTTP service."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _deterministic_token(self, pii_type: str, normalized_value: str) -> tuple[str, str]:
        digest = hmac.new(
            self.settings.vault_hmac_secret.encode("utf-8"),
            f"{pii_type}:{normalized_value}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return f"tok_{pii_type}_{digest[:24]}", digest

    async def tokenize(self, session: AsyncSession, *, pii_type: str, value: str) -> TokenizeResult:
        raw = value.strip()
        if not raw:
            raise AppError(422, "EMPTY_PII_VALUE", "Value to tokenize cannot be empty.")

        normalized = normalize_phone(raw) if pii_type == "phone" else raw
        masked = mask_pii(pii_type, normalized)

        if self.settings.vault_mode == "http":
            headers = {}
            if self.settings.vault_service_token:
                headers["Authorization"] = f"Bearer {self.settings.vault_service_token}"
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.post(
                    f"{self.settings.vault_base_url.rstrip('/')}/api/v1/vault/tokenize",
                    json={"type": pii_type, "value": normalized},
                    headers=headers,
                )
            if resp.status_code >= 400:
                raise AppError(502, "VAULT_UPSTREAM_ERROR", f"Upstream Vault tokenize failed: {resp.status_code}")
            body = resp.json()
            return TokenizeResult(
                token=body["token"],
                pii_type=body.get("type", pii_type),
                masked=body.get("masked", masked),
            )

        token, digest = self._deterministic_token(pii_type, normalized)
        existing = await session.get(VaultMockRecord, token)
        if existing is None:
            record = VaultMockRecord(
                token=token,
                pii_type=pii_type,
                value_plain=normalized,
                masked=masked,
                hmac_digest=digest,
            )
            session.add(record)
            await session.flush()
            return TokenizeResult(token=record.token, pii_type=record.pii_type, masked=record.masked)
        return TokenizeResult(token=existing.token, pii_type=existing.pii_type, masked=existing.masked)

    async def get_masked(self, session: AsyncSession, *, token: str) -> tuple[str, str]:
        if self.settings.vault_mode == "http":
            headers = {}
            if self.settings.vault_service_token:
                headers["Authorization"] = f"Bearer {self.settings.vault_service_token}"
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(
                    f"{self.settings.vault_base_url.rstrip('/')}/api/v1/vault/mask/{token}",
                    headers=headers,
                )
            if resp.status_code >= 400:
                raise AppError(resp.status_code, "TOKEN_NOT_FOUND", f"Vault token '{token}' not found.")
            body = resp.json()
            return body.get("type", "other"), body.get("masked", "****")
        rec = await session.get(VaultMockRecord, token)
        if rec is None:
            raise AppError(404, "TOKEN_NOT_FOUND", f"Vault token '{token}' not found.")
        return rec.pii_type, rec.masked

    async def detokenize(
        self,
        session: AsyncSession,
        *,
        token: str,
        reason: str,
        staff: StaffPrincipal,
        approval_id: str | None = None,
        caller_bearer_token: str | None = None,
    ) -> DetokenizeResult:
        clean_reason = (reason or "").strip()

        # Permission check: auditor cannot detokenize plaintext PII
        if staff.role == StaffRole.AUDITOR:
            audit = VaultAuditRecord(
                token=token,
                action="detokenize",
                actor_id=staff.user_id,
                actor_name=staff.name,
                actor_emp_no=staff.emp_no,
                actor_role=staff.role.value,
                reason=clean_reason or "(empty)",
                outcome="denied",
            )
            session.add(audit)
            await session.commit()
            raise AppError(403, "DETOKENIZE_FORBIDDEN", "Auditor role is not permitted to view plaintext PII.")

        # Reason check: mandatory non-empty reason
        if len(clean_reason) < 2:
            audit = VaultAuditRecord(
                token=token,
                action="detokenize",
                actor_id=staff.user_id,
                actor_name=staff.name,
                actor_emp_no=staff.emp_no,
                actor_role=staff.role.value,
                reason=clean_reason or "(missing_reason)",
                outcome="denied",
            )
            session.add(audit)
            await session.commit()
            raise AppError(
                422,
                "REASON_REQUIRED",
                "Viewing plaintext phone/PII requires a non-empty reason (at least 2 characters).",
            )

        if self.settings.vault_mode == "http":
            headers = {}
            bearer = caller_bearer_token or self.settings.vault_service_token
            if bearer:
                headers["Authorization"] = f"Bearer {bearer}"
            detok_payload = {"token": token, "reason": clean_reason}
            if approval_id:
                detok_payload["approval_id"] = approval_id
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.post(
                    f"{self.settings.vault_base_url.rstrip('/')}/api/v1/vault/detokenize",
                    json=detok_payload,
                    headers=headers,
                )
            if resp.status_code >= 400:
                raise AppError(resp.status_code, "VAULT_DETOKENIZE_FAILED", resp.text)
            body = resp.json()
            audit = VaultAuditRecord(
                token=token,
                action="detokenize",
                actor_id=staff.user_id,
                actor_name=staff.name,
                actor_emp_no=staff.emp_no,
                actor_role=staff.role.value,
                reason=clean_reason,
                outcome="allowed",
            )
            session.add(audit)
            await session.flush()
            return DetokenizeResult(
                token=body["token"],
                pii_type=body.get("type", "phone"),
                value=body["value"],
                masked=body.get("masked", mask_pii("phone", body["value"])),
                audit_id=audit.id,
            )

        rec = await session.get(VaultMockRecord, token)
        if rec is None:
            audit = VaultAuditRecord(
                token=token,
                action="detokenize",
                actor_id=staff.user_id,
                actor_name=staff.name,
                actor_emp_no=staff.emp_no,
                actor_role=staff.role.value,
                reason=clean_reason,
                outcome="denied",
            )
            session.add(audit)
            await session.commit()
            raise AppError(404, "TOKEN_NOT_FOUND", f"Vault token '{token}' not found.")

        audit = VaultAuditRecord(
            token=token,
            action="detokenize",
            actor_id=staff.user_id,
            actor_name=staff.name,
            actor_emp_no=staff.emp_no,
            actor_role=staff.role.value,
            reason=clean_reason,
            outcome="allowed",
        )
        session.add(audit)
        await session.flush()
        return DetokenizeResult(
            token=rec.token,
            pii_type=rec.pii_type,
            value=rec.value_plain,
            masked=rec.masked,
            audit_id=audit.id,
        )

    async def list_audits(self, session: AsyncSession, *, limit: int = 100) -> list[VaultAuditRecord]:
        stmt = select(VaultAuditRecord).order_by(VaultAuditRecord.created_at.desc()).limit(limit)
        res = await session.execute(stmt)
        return list(res.scalars().all())
