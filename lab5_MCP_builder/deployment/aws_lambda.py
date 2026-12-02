"""AWS Lambda deployment target (architecture hook). Not faked: it only reports readiness.

The generated package already contains lambda_handler.py. Actually publishing requires
AWS credentials, an IAM role ARN, and network access from Lambda to the database.
"""
from __future__ import annotations

import os


class LambdaNotConfigured(RuntimeError):
    pass


def lambda_readiness() -> tuple[bool, str]:
    try:
        import boto3  # type: ignore  # noqa: F401
    except ImportError:
        return False, "boto3 is not installed (pip install boto3)."
    if not (os.getenv("AWS_ACCESS_KEY_ID") or os.getenv("AWS_PROFILE")):
        return False, "No AWS credentials found (set AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY or AWS_PROFILE)."
    if not os.getenv("LAMBDA_ROLE_ARN"):
        return False, "LAMBDA_ROLE_ARN is not set."
    return True, "Ready (publishing not implemented in this lab build)."


def deploy_lambda(*_args, **_kwargs):
    ok, msg = lambda_readiness()
    raise LambdaNotConfigured(msg if not ok else "Lambda publishing is not implemented in this lab build.")
