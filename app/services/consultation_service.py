"""Consultation service coordinating AI-driven QA, vision analysis, and dossier exports."""
from __future__ import annotations

import json

from sqlalchemy.orm import Session

from app.exceptions import InvalidMediaUploadError, SecurityValidationError
from app.llm.provider import LLMProvider
from app.security import decrypt_pii, detect_prompt_injection, redact_pii
from app.services.advisory_service import AdvisoryService

_ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}


def _has_valid_image_signature(image_bytes: bytes, content_type: str) -> bool:
    """Verify binary magic-byte header matches declared image MIME type."""
    if content_type == "image/png":
        return image_bytes.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type == "image/jpeg":
        return image_bytes.startswith(b"\xff\xd8\xff")
    if content_type == "image/webp":
        return len(image_bytes) >= 12 and image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP"
    return False


class ConsultationService:
    """Enterprise service orchestrating grounded conversational intelligence and multimodal vision."""

    @staticmethod
    def answer_consultation_question(
        profile_id: str,
        session_id: str,
        question: str,
        db: Session,
        llm: LLMProvider,
    ) -> tuple[str, str]:
        """Validate inquiry, verify session ownership, fetch grounding context, and generate AI response.

        Args:
            profile_id: UUID of family profile.
            session_id: Active caller session ID.
            question: Inbound user question.
            db: Database session.
            llm: LLM provider instance.

        Returns:
            tuple[str, str]: (sanitized_question, ai_answer).

        Raises:
            SecurityValidationError: If prompt injection patterns are identified.
        """
        if detect_prompt_injection(question):
            raise SecurityValidationError(
                "Security violation: Inbound inquiry contains forbidden prompt injection patterns.",
                status_code=400,
            )

        clean_question = redact_pii(question)
        record = AdvisoryService.get_owned_profile_record(profile_id, session_id, db)

        decrypted_str = decrypt_pii(record.encrypted_details)
        details = json.loads(decrypted_str)

        household_context = (
            f"Household: {record.household_name} in {record.location_city}\n"
            f"Dwelling: {record.home_type}, Cooking Fuel: {details.get('cooking_fuel')}, "
            f"Commute: {details.get('commute_mode')}\n"
            f"Estimated Baseline AQI: {record.estimated_baseline_aqi}\n"
            f"Vulnerability Tier: {details.get('vulnerability_tier')}\n"
            f"Vulnerable Members: {', '.join(details.get('vulnerable_members', []))}\n"
        )

        answer = llm.generate_air_consultation(
            question=clean_question,
            household_context=household_context,
        )

        return clean_question, answer

    @staticmethod
    def get_export_dossier_markdown(
        profile_id: str,
        session_id: str,
        db: Session,
    ) -> tuple[str, str]:
        """Fetch saved Markdown air dossier for download after verifying session ownership.

        Args:
            profile_id: UUID of family profile.
            session_id: Active caller session ID.
            db: Database session.

        Returns:
            tuple[str, str]: (filename, markdown_content).
        """
        record = AdvisoryService.get_owned_profile_record(profile_id, session_id, db)

        decrypted_str = decrypt_pii(record.encrypted_details)
        details = json.loads(decrypted_str)
        action_plan_md = details.get("action_plan_markdown", "# Family Air Quality Action Plan\n\nNo details available.")
        filename = f"aerosense_action_plan_{record.household_name.replace(' ', '_').lower()}.md"

        return filename, action_plan_md

    @staticmethod
    def analyze_image_stream(
        image_bytes: bytes,
        filename: str,
        content_type: str,
        prompt: str | None,
        llm: LLMProvider,
    ) -> str:
        """Validate image MIME & magic bytes, then run multimodal smog/filter visual analysis.

        Args:
            image_bytes: Binary image data.
            filename: Original uploaded filename.
            content_type: MIME type of the uploaded file.
            prompt: Optional guiding context prompt.
            llm: LLM provider instance.

        Returns:
            str: Grounded visual inspection analysis.

        Raises:
            InvalidMediaUploadError: If MIME type or binary header signature is invalid.
        """
        if content_type not in _ALLOWED_MIME_TYPES:
            raise InvalidMediaUploadError(
                f"Unsupported image type '{content_type}'. Must be JPEG, PNG, or WebP."
            )
        if not image_bytes or not _has_valid_image_signature(image_bytes, content_type):
            raise InvalidMediaUploadError(
                f"Uploaded file '{filename}' does not match a valid {content_type} binary signature."
            )

        user_prompt = prompt or "Analyze this image for urban smog severity, atmospheric visibility, or air filter status."
        return llm.analyze_smog_image(
            image_bytes=image_bytes,
            mime_type=content_type,
            prompt=user_prompt,
        )
