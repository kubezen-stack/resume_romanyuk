from flask import current_app
from flask_mail import Message

from . import mail


def send_notification(subject: str, recipients: list[str], body: str) -> None:
    if current_app.config["MAIL_DELIVERY"] == "console":
        current_app.logger.info(
            "Email notification\nTo: %s\nSubject: %s\n\n%s",
            ", ".join(recipients),
            subject,
            body,
        )
        return

    mail.send(
        Message(
            subject=subject,
            recipients=recipients,
            body=body,
        )
    )
