# pragma version ^0.4.3
# @license MIT

struct LoanTerms:
    loanAmount: uint256
    colTokenIds: DynArray[uint256, 5]
    colTokenAmounts: DynArray[uint256, 5]
    loanToken: address
    lender: address
    borrower: address
    interestRate: uint48
    maturity: uint32
    start_timestamp: uint32
