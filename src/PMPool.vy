# pragma version ^0.4.3
# @license MIT

from ethereum.ercs import IERC20

import interfaces.IConditionalTokens as IConditionalTokens
import EIP712
import Types

initializes: EIP712

CONDITIONAL_TOKENS: constant(
    address
) = 0x4D97DCd97eC945f40cF65F87097ACe5EA0476045

SECONDS_PER_YEAR: constant(uint256) = 365 * 24 * 60 * 60
BPS: constant(uint256) = 10_000

current_loan_id: public(uint256)
loans: public(HashMap[uint256, Types.LoanTerms])


@deploy
def __init__(name: String[32], version: String[32]):
    EIP712.__init__(name, version)


@external
def create_loan(
    terms: Types.LoanTerms,
    quote_sig: Bytes[65],
    req_sig: Bytes[65],
    accept_sig: Bytes[65],
    request_expiry: uint32,
    quote_expiry: uint32,
    accept_expiry: uint32,
):
    loan_req_hash: bytes32 = EIP712._verify_borrower_signatures(
        terms, req_sig, accept_sig, request_expiry, accept_expiry
    )
    EIP712._verify_lender_signature(
        terms, loan_req_hash, quote_expiry, quote_sig
    )

    self.current_loan_id += 1
    stored_terms: Types.LoanTerms = terms
    stored_terms.start_timestamp = convert(block.timestamp, uint32)
    assert stored_terms.start_timestamp < terms.maturity
    self.loans[self.current_loan_id] = stored_terms

    extcall IConditionalTokens(CONDITIONAL_TOKENS).safeBatchTransferFrom(
        terms.borrower,
        self,
        terms.colTokenIds,
        terms.colTokenAmounts,
        empty(Bytes[1]),
    )
    extcall IERC20(terms.loanToken).transferFrom(
        terms.lender,
        terms.borrower,
        terms.loanAmount,
        default_return_value=True,
    )


@external
def repay_loan(loan_id: uint256):
    loan: Types.LoanTerms = self.loans[loan_id]

    assert msg.sender == loan.borrower, "Only borrower"
    assert convert(block.timestamp, uint32) < loan.maturity, "Loan expired"

    elapsed: uint256 = block.timestamp - convert(loan.start_timestamp, uint256)
    repay_amount: uint256 = loan.loanAmount + self._calc_interest(
        loan.loanAmount, loan.interestRate, elapsed
    )

    self.loans[loan_id] = empty(Types.LoanTerms)

    extcall IConditionalTokens(CONDITIONAL_TOKENS).safeBatchTransferFrom(
        self,
        loan.borrower,
        loan.colTokenIds,
        loan.colTokenAmounts,
        empty(Bytes[1]),
    )
    extcall IERC20(loan.loanToken).transferFrom(
        loan.borrower, loan.lender, repay_amount, default_return_value=True
    )


@external
def claim_collateral(loan_id: uint256):
    loan: Types.LoanTerms = self.loans[loan_id]

    assert msg.sender == loan.lender, "Only lender"
    assert (
        convert(block.timestamp, uint32) >= loan.maturity
    ), "Loan still active"

    self.loans[loan_id] = empty(Types.LoanTerms)

    extcall IConditionalTokens(CONDITIONAL_TOKENS).safeBatchTransferFrom(
        self,
        loan.lender,
        loan.colTokenIds,
        loan.colTokenAmounts,
        empty(Bytes[1]),
    )


@external
@view
def calc_repay_amount(loan_id: uint256) -> uint256:
    loan: Types.LoanTerms = self.loans[loan_id]
    elapsed: uint256 = block.timestamp - convert(loan.start_timestamp, uint256)
    return loan.loanAmount + self._calc_interest(
        loan.loanAmount, loan.interestRate, elapsed
    )


@internal
@pure
def _calc_interest(
    loan_amount: uint256, interest_rate: uint48, elapsed: uint256
) -> uint256:
    return (loan_amount * convert(interest_rate, uint256) * elapsed) // (
        BPS * SECONDS_PER_YEAR
    )


@external
@view
def nonces(account: address) -> uint256:
    return EIP712.nonces[account]


@external
def onERC1155BatchReceived(
    operator: address,
    _from: address,
    ids: DynArray[uint256, 5],
    values: DynArray[uint256, 5],
    data: Bytes[1024],
) -> bytes4:
    return 0xbc197c81
