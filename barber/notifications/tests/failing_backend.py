"""A backend whose failure text is full of personal data, as a real provider's often is.

Providers echo the number or address in their errors ("cannot deliver to +49..."). The tests use
this to prove that none of that reaches the logs.
"""


class ProviderRejected(Exception):
    pass


class LeakyFailingBackend:
    def send(self, message):
        raise ProviderRejected(
            f"Cannot deliver to {message.to}: {message.subject} {message.body} "
            f"(recipient {message.to})"
        )
