# P2P Polymarket lending via RFQ

A simple fixed-term, overcollateralized lending protocol for ERC-1155 prediction market positions

Borrowers create and sign loan requests off-chain, lenders quote interest rates against those requests, and both parties authorize the final agreement using EIP-712 signatures. The loan is then settled on-chain in a single transaction.

The protocol enables borrowers to obtain liquidity without selling their prediction market positions.

Borrowers lock ERC-1155 Conditional Tokens as collateral.
Lenders provide an ERC-20 loan asset.
Loans are fixed-term with a fixed interest rate.
There are no liquidations.
If the borrower repays before maturity, they receive their collateral back.
If the borrower does not repay before maturity, the lender claims the collateral.

Loan Lifecycle

1. Borrower creates a loan request

The borrower defines the desired loan terms and signs them using EIP-712.

The request specifies:

Loan amount
Collateral token IDs
Collateral amounts
Loan token
Borrower address
Loan maturity

At this stage, no lender has been selected.

2. Lender submits a quote

A lender reviews the request and decides whether to fund it.

If interested, the lender signs a quote containing:

The requested loan terms
Their address
The interest rate they are willing to lend at

3. Borrower accepts the quote

The borrower reviews the offered interest rate.

If acceptable, they sign an acceptance message referencing the lender's quote.

4. Loan creation

Anyone may submit the signed messages on-chain by calling create_loan().

The contract:

Verifies the borrower's request signature.
Verifies the borrower's acceptance signature.
Verifies the lender's quote signature.
Stores the loan.
Transfers the ERC-1155 collateral from the borrower into escrow.
Transfers the ERC-20 loan principal from the lender to the borrower.

The loan is now active.

5. Repayment

Before maturity, only the borrower may repay the loan.

The borrower repays:

Principal
Accrued interest

Once repayment succeeds:

The lender receives the repayment.
The borrower receives all escrowed collateral back.

6. Default

If the loan reaches maturity without repayment, the borrower defaults.

Only the lender may call claim_collateral().

Once claimed:

The lender receives the ERC-1155 collateral.
The borrower keeps the borrowed funds.
