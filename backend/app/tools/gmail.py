import base64
from email.message import EmailMessage
from email.policy import SMTP
from uuid import UUID

from email_validator import EmailNotValidError, validate_email

from app.tools.google import GoogleAPIError, post_google_json


def validate_recipient(recipient: str) -> str:
    if not isinstance(recipient, str) or not recipient.isprintable():
        raise GoogleAPIError("INVALID_RECIPIENT")

    try:
        address = validate_email(
            recipient,
            check_deliverability=False,
            allow_smtputf8=False,
        )
    except EmailNotValidError:
        raise GoogleAPIError("INVALID_RECIPIENT") from None

    return address.ascii_email


def validate_draft_content(subject: str, body: str) -> None:
    if (
        not isinstance(subject, str)
        or not subject.strip()
        or len(subject) > 160
        or not subject.isprintable()
    ):
        raise GoogleAPIError("INVALID_DRAFT_SUBJECT")

    if (
        not isinstance(body, str)
        or not body.strip()
        or len(body) > 4000
        or not all(
            char.isprintable() or char in "\n\t"
            for char in body
        )
    ):
        raise GoogleAPIError("INVALID_DRAFT_BODY")


def validate_draft(
    recipient: str,
    subject: str,
    body: str,
) -> str:
    recipient = validate_recipient(recipient)
    validate_draft_content(subject, body)

    return recipient


def create_draft(
    owner_id: UUID,
    generation: UUID,
    recipient: str,
    subject: str,
    body: str,
) -> str:
    recipient = validate_draft(recipient, subject, body)

    message = EmailMessage(policy=SMTP)
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)

    raw = base64.urlsafe_b64encode(
        message.as_bytes()
    ).decode("ascii")

    data = post_google_json(
        "create_draft",
        owner_id,
        generation,
        {"message": {"raw": raw}},
    )

    draft_id = data.get("id")

    if (
        not isinstance(draft_id, str)
        or not 1 <= len(draft_id) <= 256
        or not draft_id.isprintable()
        or draft_id != draft_id.strip()
    ):
        raise GoogleAPIError("GOOGLE_WRITE_UNKNOWN")

    return draft_id