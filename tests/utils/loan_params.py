"""
Loan parameter factories for PMPool tests.

A ``LoanParams`` object holds all the fields needed to construct a ``LoanTerms``
struct and the three EIP-712 signatures.  Use ``make_loan_params`` to create one
with sensible defaults that can be easily overridden per test.
"""

from dataclasses import dataclass, field, replace as dc_replace

# Far-future timestamps so tests never hit expiry unless intentionally set
_FAR_FUTURE = 4_000_000_000


@dataclass
class LoanParams:
    loan_amount: int = 1_000 * 10**6
    col_token_ids: list = field(
        default_factory=lambda: []
    )  # filled in by funded_accounts
    col_token_amounts: list = field(default_factory=lambda: [500, 500])  # YES/NO split
    interest_rate: int = 500
    maturity: int = _FAR_FUTURE
    request_expiry: int = _FAR_FUTURE
    quote_expiry: int = _FAR_FUTURE
    accept_expiry: int = _FAR_FUTURE


def make_loan_params(**overrides) -> LoanParams:
    """
    Return a ``LoanParams`` with default values, applying any keyword overrides.

    Example::

        params = make_loan_params(loan_amount=500 * 10**18, interest_rate=1000)
    """
    base = LoanParams()
    return dc_replace(base, **overrides)


def loan_terms_tuple(
    params: LoanParams,
    loan_token: str,
    lender: str,
    borrower: str,
    quote_sig: bytes,
    accept_sig: bytes,
) -> tuple:
    """
    Build the LoanTerms tuple expected by the Vyper struct:
    (loanAmount, colTokenIds, colTokenAmounts, loanToken, lender, borrower,
     interestRate, maturity, start_timestamp)

    start_timestamp is set to 0 here — the contract overwrites it with block.timestamp on creation.
    quote_sig and accept_sig are kept as parameters for API consistency but are no longer
    part of the on-chain struct; they are passed as separate arguments to create_loan.
    """
    return (
        params.loan_amount,
        params.col_token_ids,
        params.col_token_amounts,
        loan_token,
        lender,
        borrower,
        params.interest_rate,
        params.maturity,
        0,  # startTimestamp — set by contract
    )
