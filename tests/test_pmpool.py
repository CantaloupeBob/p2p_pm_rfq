"""
PMPool integration tests.

Each test that accepts ``funded_accounts`` is automatically run for every
scenario defined in ``conftest.LOAN_PARAM_SCENARIOS``.
"""

import pytest
import boa
from eth_account import Account

from tests.utils.eip712 import domain_separator, build_loan_signatures
from tests.utils.loan_params import loan_terms_tuple


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get_domain_sep(pool_contract, name: str = "PMPool", version: str = "1") -> bytes:
    chain_id = boa.loads(
        "# pragma version ^0.4.3\n@view\n@external\ndef chain_id() -> uint256:\n    return chain.id"
    ).chain_id()
    return domain_separator(pool_contract.address, chain_id, name, version)


def _build_and_submit_loan(
    pool_contract, loan_token, borrower_account, lender_account, loan_params
):
    """Build all three EIP-712 signatures and call create_loan."""
    dsep = _get_domain_sep(pool_contract)
    nonce = pool_contract.nonces(borrower_account.address)

    sigs = build_loan_signatures(
        domain_sep=dsep,
        loan_amount=loan_params.loan_amount,
        col_token_ids=loan_params.col_token_ids,
        col_token_amounts=loan_params.col_token_amounts,
        loan_token=loan_token.address,
        borrower_address=borrower_account.address,
        borrower_key=borrower_account.key,
        lender_address=lender_account.address,
        lender_key=lender_account.key,
        maturity=loan_params.maturity,
        request_expiry=loan_params.request_expiry,
        quote_expiry=loan_params.quote_expiry,
        accept_expiry=loan_params.accept_expiry,
        interest_rate=loan_params.interest_rate,
        nonce=nonce,
    )

    terms = loan_terms_tuple(
        loan_params,
        loan_token=loan_token.address,
        lender=lender_account.address,
        borrower=borrower_account.address,
        quote_sig=sigs.quote_sig,
        accept_sig=sigs.accept_sig,
    )

    pool_contract.create_loan(
        terms,
        sigs.quote_sig,
        sigs.req_sig,
        sigs.accept_sig,
        loan_params.request_expiry,
        loan_params.quote_expiry,
        loan_params.accept_expiry,
    )
    return terms


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_create_loan_increments_loan_id(
    pool_contract,
    conditional_tokens_contract,
    borrower_account,
    lender_account,
    funded_accounts,
):
    loan_token, loan_params = funded_accounts
    before = pool_contract.current_loan_id()
    _build_and_submit_loan(
        pool_contract, loan_token, borrower_account, lender_account, loan_params
    )
    assert pool_contract.current_loan_id() == before + 1


def test_create_loan_transfers_collateral(
    pool_contract,
    conditional_tokens_contract,
    borrower_account,
    lender_account,
    funded_accounts,
):
    loan_token, loan_params = funded_accounts
    for tid, amt in zip(loan_params.col_token_ids, loan_params.col_token_amounts):
        assert conditional_tokens_contract.balanceOf(pool_contract.address, tid) == 0
        assert (
            conditional_tokens_contract.balanceOf(borrower_account.address, tid) == amt
        )

    _build_and_submit_loan(
        pool_contract, loan_token, borrower_account, lender_account, loan_params
    )

    for tid, amt in zip(loan_params.col_token_ids, loan_params.col_token_amounts):
        assert conditional_tokens_contract.balanceOf(pool_contract.address, tid) == amt
        assert conditional_tokens_contract.balanceOf(borrower_account.address, tid) == 0


def test_create_loan_transfers_loan_token(
    pool_contract,
    conditional_tokens_contract,
    borrower_account,
    lender_account,
    funded_accounts,
):
    loan_token, loan_params = funded_accounts
    lender_before = loan_token.balanceOf(lender_account.address)
    assert loan_token.balanceOf(borrower_account.address) == 0
    _build_and_submit_loan(
        pool_contract, loan_token, borrower_account, lender_account, loan_params
    )
    assert loan_token.balanceOf(borrower_account.address) == loan_params.loan_amount
    assert (
        loan_token.balanceOf(lender_account.address)
        == lender_before - loan_params.loan_amount
    )


def test_create_loan_stores_terms(
    pool_contract,
    conditional_tokens_contract,
    borrower_account,
    lender_account,
    funded_accounts,
):
    loan_token, loan_params = funded_accounts
    ts_before = boa.env.evm.patch.timestamp
    _build_and_submit_loan(
        pool_contract, loan_token, borrower_account, lender_account, loan_params
    )
    ts_after = boa.env.evm.patch.timestamp
    stored = pool_contract.loans(pool_contract.current_loan_id())
    assert stored.loanAmount == loan_params.loan_amount
    assert stored.interestRate == loan_params.interest_rate
    assert stored.maturity == loan_params.maturity
    assert stored.borrower == borrower_account.address
    assert stored.lender == lender_account.address
    assert ts_before <= stored.start_timestamp <= ts_after


def test_create_loan_increments_borrower_nonce(
    pool_contract,
    conditional_tokens_contract,
    borrower_account,
    lender_account,
    funded_accounts,
):
    loan_token, loan_params = funded_accounts
    nonce_before = pool_contract.nonces(borrower_account.address)
    _build_and_submit_loan(
        pool_contract, loan_token, borrower_account, lender_account, loan_params
    )
    assert pool_contract.nonces(borrower_account.address) == nonce_before + 1


def test_create_loan_rejects_expired_request(
    pool_contract, borrower_account, lender_account, funded_accounts
):
    """create_loan reverts when the request signature has expired."""
    from dataclasses import asdict, replace as dc_replace

    loan_token, loan_params = funded_accounts
    expired = dc_replace(loan_params, request_expiry=1)
    dsep = _get_domain_sep(pool_contract)
    nonce = pool_contract.nonces(borrower_account.address)

    sigs = build_loan_signatures(
        domain_sep=dsep,
        loan_amount=expired.loan_amount,
        col_token_ids=expired.col_token_ids,
        col_token_amounts=expired.col_token_amounts,
        loan_token=loan_token.address,
        borrower_address=borrower_account.address,
        borrower_key=borrower_account.key,
        lender_address=lender_account.address,
        lender_key=lender_account.key,
        maturity=expired.maturity,
        request_expiry=expired.request_expiry,
        quote_expiry=expired.quote_expiry,
        accept_expiry=expired.accept_expiry,
        interest_rate=expired.interest_rate,
        nonce=nonce,
    )
    terms = loan_terms_tuple(
        expired,
        loan_token=loan_token.address,
        lender=lender_account.address,
        borrower=borrower_account.address,
        quote_sig=sigs.quote_sig,
        accept_sig=sigs.accept_sig,
    )
    with pytest.raises(Exception, match="Request expired"):
        pool_contract.create_loan(
            terms,
            sigs.quote_sig,
            sigs.req_sig,
            sigs.accept_sig,
            expired.request_expiry,
            expired.quote_expiry,
            expired.accept_expiry,
        )


def test_create_loan_rejects_wrong_borrower_signature(
    pool_contract, borrower_account, lender_account, funded_accounts
):
    """create_loan reverts when the loan request is signed by the wrong key."""
    loan_token, loan_params = funded_accounts
    dsep = _get_domain_sep(pool_contract)
    nonce = pool_contract.nonces(borrower_account.address)

    sigs = build_loan_signatures(
        domain_sep=dsep,
        loan_amount=loan_params.loan_amount,
        col_token_ids=loan_params.col_token_ids,
        col_token_amounts=loan_params.col_token_amounts,
        loan_token=loan_token.address,
        borrower_address=borrower_account.address,
        borrower_key=lender_account.key,  # wrong key
        lender_address=lender_account.address,
        lender_key=lender_account.key,
        maturity=loan_params.maturity,
        request_expiry=loan_params.request_expiry,
        quote_expiry=loan_params.quote_expiry,
        accept_expiry=loan_params.accept_expiry,
        interest_rate=loan_params.interest_rate,
        nonce=nonce,
    )
    terms = loan_terms_tuple(
        loan_params,
        loan_token=loan_token.address,
        lender=lender_account.address,
        borrower=borrower_account.address,
        quote_sig=sigs.quote_sig,
        accept_sig=sigs.accept_sig,
    )
    with pytest.raises(Exception, match="Incorrect loan request signature"):
        pool_contract.create_loan(
            terms,
            sigs.quote_sig,
            sigs.req_sig,
            sigs.accept_sig,
            loan_params.request_expiry,
            loan_params.quote_expiry,
            loan_params.accept_expiry,
        )


# ---------------------------------------------------------------------------
# Repayment tests
# ---------------------------------------------------------------------------


def test_repay_loan_returns_collateral(
    pool_contract,
    conditional_tokens_contract,
    borrower_account,
    lender_account,
    funded_accounts,
):
    """Borrower gets collateral tokens back after repayment."""
    loan_token, loan_params = funded_accounts
    _build_and_submit_loan(
        pool_contract, loan_token, borrower_account, lender_account, loan_params
    )
    loan_id = pool_contract.current_loan_id()

    # Fund borrower to repay
    repay_amount = pool_contract.calc_repay_amount(loan_id)
    loan_token.mint(borrower_account.address, repay_amount)
    with boa.env.prank(borrower_account.address):
        loan_token.approve(pool_contract.address, repay_amount)
        pool_contract.repay_loan(loan_id)

    for tid, amt in zip(loan_params.col_token_ids, loan_params.col_token_amounts):
        assert (
            conditional_tokens_contract.balanceOf(borrower_account.address, tid) == amt
        )
        assert conditional_tokens_contract.balanceOf(pool_contract.address, tid) == 0


def test_repay_loan_transfers_repay_amount_to_lender(
    pool_contract,
    conditional_tokens_contract,
    borrower_account,
    lender_account,
    funded_accounts,
):
    """Lender receives principal + interest after repayment."""
    loan_token, loan_params = funded_accounts
    _build_and_submit_loan(
        pool_contract, loan_token, borrower_account, lender_account, loan_params
    )
    loan_id = pool_contract.current_loan_id()

    boa.env.time_travel(seconds=30 * 24 * 60 * 60)  # 30 days

    repay_amount = pool_contract.calc_repay_amount(loan_id)
    loan_token.mint(borrower_account.address, repay_amount)
    lender_before = loan_token.balanceOf(lender_account.address)
    borrower_before = loan_token.balanceOf(borrower_account.address)
    with boa.env.prank(borrower_account.address):
        loan_token.approve(pool_contract.address, repay_amount)
        pool_contract.repay_loan(loan_id)

    assert loan_token.balanceOf(lender_account.address) == lender_before + repay_amount
    assert (
        loan_token.balanceOf(borrower_account.address) == borrower_before - repay_amount
    )


def test_repay_loan_clears_stored_terms(
    pool_contract,
    conditional_tokens_contract,
    borrower_account,
    lender_account,
    funded_accounts,
):
    """Loan entry is zeroed out after repayment."""
    loan_token, loan_params = funded_accounts
    _build_and_submit_loan(
        pool_contract, loan_token, borrower_account, lender_account, loan_params
    )
    loan_id = pool_contract.current_loan_id()

    repay_amount = pool_contract.calc_repay_amount(loan_id)
    loan_token.mint(borrower_account.address, repay_amount)
    with boa.env.prank(borrower_account.address):
        loan_token.approve(pool_contract.address, repay_amount)
        pool_contract.repay_loan(loan_id)

    stored = pool_contract.loans(loan_id)
    assert stored.loanAmount == 0
    assert stored.borrower == "0x0000000000000000000000000000000000000000"


def test_repay_loan_reverts_after_maturity(
    pool_contract,
    conditional_tokens_contract,
    borrower_account,
    lender_account,
    funded_accounts,
):
    """repay_loan reverts when the loan has already matured."""
    from dataclasses import replace as dc_replace

    loan_token, loan_params = funded_accounts
    # Set maturity to 1 second from now
    ts = boa.env.evm.patch.timestamp
    params = dc_replace(loan_params, maturity=ts + 1)

    _build_and_submit_loan(
        pool_contract, loan_token, borrower_account, lender_account, params
    )
    loan_id = pool_contract.current_loan_id()

    boa.env.time_travel(seconds=2)  # past maturity

    repay_amount = pool_contract.calc_repay_amount(loan_id)
    loan_token.mint(borrower_account.address, repay_amount)
    with boa.env.prank(borrower_account.address):
        loan_token.approve(pool_contract.address, repay_amount)
        with pytest.raises(Exception, match="Loan expired"):
            pool_contract.repay_loan(loan_id)


def test_repay_loan_reverts_for_non_borrower(
    pool_contract,
    conditional_tokens_contract,
    borrower_account,
    lender_account,
    funded_accounts,
):
    """Only the borrower can repay the loan."""
    loan_token, loan_params = funded_accounts
    _build_and_submit_loan(
        pool_contract, loan_token, borrower_account, lender_account, loan_params
    )
    loan_id = pool_contract.current_loan_id()

    repay_amount = pool_contract.calc_repay_amount(loan_id)
    loan_token.mint(lender_account.address, repay_amount)
    with boa.env.prank(lender_account.address):
        loan_token.approve(pool_contract.address, repay_amount)
        with pytest.raises(Exception, match="Only borrower"):
            pool_contract.repay_loan(loan_id)


# ---------------------------------------------------------------------------
# Claim collateral tests
# ---------------------------------------------------------------------------


def test_claim_defaulted_collateral(
    pool_contract,
    conditional_tokens_contract,
    borrower_account,
    lender_account,
    funded_accounts,
):
    loan_token, loan_params = funded_accounts
    _build_and_submit_loan(
        pool_contract, loan_token, borrower_account, lender_account, loan_params
    )
    loan_id = pool_contract.current_loan_id()

    boa.env.time_travel(seconds=loan_params.maturity - boa.env.evm.patch.timestamp + 1)

    for tid, amt in zip(loan_params.col_token_ids, loan_params.col_token_amounts):
        assert conditional_tokens_contract.balanceOf(borrower_account.address, tid) == 0
        assert conditional_tokens_contract.balanceOf(pool_contract.address, tid) == amt

    with boa.env.prank(lender_account.address):
        pool_contract.claim_collateral(loan_id)

    for tid, amt in zip(loan_params.col_token_ids, loan_params.col_token_amounts):
        assert conditional_tokens_contract.balanceOf(lender_account.address, tid) == amt
        assert conditional_tokens_contract.balanceOf(pool_contract.address, tid) == 0


# ---------------------------------------------------------------------------
# Interest rate — fuzz test
# ---------------------------------------------------------------------------

from hypothesis import given, settings, HealthCheck
from boa.test.strategies import strategy

SECONDS_PER_YEAR = 365 * 24 * 60 * 60


def _expected_interest(loan_amount: int, rate_bps: int, elapsed_seconds: int) -> int:
    """Python mirror of PMPool._calc_interest (integer division)."""
    return (loan_amount * rate_bps * elapsed_seconds) // (10_000 * SECONDS_PER_YEAR)


@settings(max_examples=250, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    elapsed=strategy("uint32"),
    rate=strategy("uint48"),
    principal=strategy("uint256", min_value=1, max_value=10**30),
)
def test_fuzz_calc_interest_matches_python(
    pool_contract,
    borrower_account,
    lender_account,
    funded_accounts,
    elapsed,
    rate,
    principal,
):
    """
    Property: calc_repay_amount must equal principal + _calc_interest for any
    combination of principal, rate (bps), and elapsed seconds.
    """
    from dataclasses import replace as dc_replace

    loan_token, loan_params = funded_accounts

    params = dc_replace(loan_params, loan_amount=principal, interest_rate=rate)

    loan_token.mint(lender_account.address, principal)
    with boa.env.prank(lender_account.address):
        loan_token.approve(pool_contract.address, principal)

    _build_and_submit_loan(
        pool_contract, loan_token, borrower_account, lender_account, params
    )
    loan_id = pool_contract.current_loan_id()

    boa.env.time_travel(seconds=int(elapsed))

    expected = principal + _expected_interest(principal, rate, elapsed)
    assert (
        pool_contract.calc_repay_amount(loan_id) == expected
    ), f"principal={principal} rate={rate} elapsed={elapsed}"
