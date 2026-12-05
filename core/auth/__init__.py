"""Face and voice login and registration (UC-01, UC-13)."""


class AuthError(Exception):
    """A login or registration step was refused. The message is shown to the user."""


class TrainingError(Exception):
    """The face or voice model could not be trained."""
