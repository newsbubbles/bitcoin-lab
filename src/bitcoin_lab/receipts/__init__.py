"""Receipts: what went in, what came out, and which rules were used.

A receipt has no clock in it. The same request always gives the same receipt, so two parties can compare
receipts to know that they ran the same thing. A digest is SHA-256 of JSON with sorted keys.
"""

from bitcoin_lab.receipts.receipt import (
    LIMITATIONS,
    RECEIPT_FORMAT,
    describe_step,
    digest,
    operation_receipt,
    step_receipt,
)

__all__ = [
    "LIMITATIONS",
    "RECEIPT_FORMAT",
    "describe_step",
    "digest",
    "operation_receipt",
    "step_receipt",
]
