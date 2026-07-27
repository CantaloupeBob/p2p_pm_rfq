"""
Global test fixtures for PMPool.

Uses the live Polymarket market "Clarity Act signed into law in 2026?"
  conditionId: 0x9cb23d04b2ded06147482076688b69b487a8d982c63ebdda2ab3678cf27cf390

Tests fork Polygon mainnet so the real ConditionalTokens contract is available.
Set POLYGON_RPC_URL in .env.

Collateral tokens are obtained by querying the real CT contract for position IDs
backed by pUSD (0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB), then writing the
borrower's balance directly into CT storage — matching live Polymarket state exactly.
"""

import json
import os
import pytest
import boa
from eth_account import Account
from eth_utils import keccak

from tests.utils.loan_params import LoanParams, make_loan_params

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

NAME = "PMPool"
VERSION = "1"

CT_ADDRESS = "0x4D97DCd97eC945f40cF65F87097ACe5EA0476045"
PUSD_ADDRESS = "0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB"
CONDITION_ID = bytes.fromhex(
    "9cb23d04b2ded06147482076688b69b487a8d982c63ebdda2ab3678cf27cf390"
)

# YES = index 0 (partition bit 1), NO = index 1 (partition bit 2)
CT_PARTITION = [1, 2]

_BORROWER_KEY = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"
_LENDER_KEY = "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d"

# ---------------------------------------------------------------------------
# Mock ERC-20
# ---------------------------------------------------------------------------

MOCK_ERC20_SOURCE = """
# pragma version ^0.4.3
balanceOf: public(HashMap[address, uint256])
allowance: public(HashMap[address, HashMap[address, uint256]])

@external
def mint(to: address, amount: uint256):
    self.balanceOf[to] += amount

@external
def approve(spender: address, amount: uint256) -> bool:
    self.allowance[msg.sender][spender] = amount
    return True

@external
def transferFrom(sender: address, recipient: address, amount: uint256) -> bool:
    self.allowance[sender][msg.sender] -= amount
    self.balanceOf[sender] -= amount
    self.balanceOf[recipient] += amount
    return True
"""

# ---------------------------------------------------------------------------
# Conditional-tokens ABI
# ---------------------------------------------------------------------------

CT_ABI = json.dumps(
    [
        {
            "name": "getCollectionId",
            "type": "function",
            "stateMutability": "view",
            "inputs": [
                {"name": "parentCollectionId", "type": "bytes32"},
                {"name": "conditionId", "type": "bytes32"},
                {"name": "indexSet", "type": "uint256"},
            ],
            "outputs": [{"name": "", "type": "bytes32"}],
        },
        {
            "name": "getPositionId",
            "type": "function",
            "stateMutability": "pure",
            "inputs": [
                {"name": "collateralToken", "type": "address"},
                {"name": "collectionId", "type": "bytes32"},
            ],
            "outputs": [{"name": "", "type": "uint256"}],
        },
        {
            "name": "setApprovalForAll",
            "type": "function",
            "stateMutability": "nonpayable",
            "inputs": [
                {"name": "operator", "type": "address"},
                {"name": "approved", "type": "bool"},
            ],
            "outputs": [],
        },
        {
            "name": "balanceOf",
            "type": "function",
            "stateMutability": "view",
            "inputs": [
                {"name": "owner", "type": "address"},
                {"name": "id", "type": "uint256"},
            ],
            "outputs": [{"name": "", "type": "uint256"}],
        },
        {
            "name": "safeBatchTransferFrom",
            "type": "function",
            "stateMutability": "nonpayable",
            "inputs": [
                {"name": "_from", "type": "address"},
                {"name": "_to", "type": "address"},
                {"name": "_ids", "type": "uint256[]"},
                {"name": "_values", "type": "uint256[]"},
                {"name": "_data", "type": "bytes"},
            ],
            "outputs": [],
        },
    ]
)

# ---------------------------------------------------------------------------
# Loan parameter scenarios  (col_token_ids filled in by funded_accounts)
# ---------------------------------------------------------------------------

LOAN_PARAM_SCENARIOS = [
    pytest.param(
        make_loan_params(loan_amount=1_000 * 10**6), id="1000_col_default_rate"
    ),
    pytest.param(
        make_loan_params(loan_amount=500 * 10**6, interest_rate=1_000),
        id="500_col_high_rate",
    ),
]

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def polygon_fork():
    rpc_url = os.environ.get("POLYGON_RPC_URL", "https://polygon-rpc.com")
    boa.fork(rpc_url, block_identifier="latest", allow_dirty=True)
    yield


@pytest.fixture(scope="module")
def borrower_account(polygon_fork):
    acct = Account.from_key(_BORROWER_KEY)
    # Clear any mainnet bytecode at this address so CT's safeBatchTransferFrom
    # treats the borrower as an EOA and does not call onERC1155BatchReceived.
    boa.env.set_code(acct.address, b"")
    return acct


@pytest.fixture(scope="module")
def lender_account(polygon_fork):
    acct = Account.from_key(_LENDER_KEY)
    boa.env.set_code(acct.address, b"")
    return acct


@pytest.fixture(scope="module")
def pool_contract(polygon_fork):
    with open("src/PMPool.vy") as f:
        source = f.read()
    return boa.loads(source, NAME, VERSION)


@pytest.fixture
def conditional_tokens_contract(polygon_fork):
    return boa.loads_abi(CT_ABI).at(CT_ADDRESS)


@pytest.fixture(params=LOAN_PARAM_SCENARIOS)
def loan_params(request) -> LoanParams:
    return request.param


@pytest.fixture
def funded_accounts(
    polygon_fork,
    conditional_tokens_contract,
    pool_contract,
    borrower_account,
    lender_account,
    loan_params,
):
    """
    - Lender: receives mock loan tokens, approves pool.
    - Borrower: splits real CT positions using a mock collateral token,
                approves pool to transfer them.
    Returns updated LoanParams with real position token IDs.
    """
    # Loan token: fresh mock ERC-20
    loan_token = boa.loads(MOCK_ERC20_SOURCE)
    loan_token.mint(lender_account.address, loan_params.loan_amount)
    with boa.env.prank(lender_account.address):
        loan_token.approve(pool_contract.address, loan_params.loan_amount)

    # Use the real pUSD collateral address so position IDs match live Polymarket state.
    parent = b"\x00" * 32

    col_token_ids = [
        conditional_tokens_contract.getPositionId(
            PUSD_ADDRESS,
            conditional_tokens_contract.getCollectionId(parent, CONDITION_ID, p),
        )
        for p in CT_PARTITION
    ]

    # Write balances directly into CT storage (ERC-1155 _balances mapping).
    # Probe once to find the correct storage slot for _balances[id][owner].
    probe_id = col_token_ids[0]
    probe_amt = 99999
    slot = _find_erc1155_balance_slot(
        CT_ADDRESS, probe_id, borrower_account.address, probe_amt
    )

    for tid, amt in zip(col_token_ids, loan_params.col_token_amounts):
        s = _erc1155_slot(slot, tid, borrower_account.address)
        boa.env.set_storage(CT_ADDRESS, s, amt)

    with boa.env.prank(borrower_account.address):
        conditional_tokens_contract.setApprovalForAll(pool_contract.address, True)

    from dataclasses import replace as dc_replace

    updated = dc_replace(loan_params, col_token_ids=col_token_ids)
    return loan_token, updated


# ---------------------------------------------------------------------------
# Storage helpers
# ---------------------------------------------------------------------------


def _erc1155_slot(base_slot: int, token_id: int, owner: str) -> int:
    from eth_abi import encode as abi_encode

    outer = int.from_bytes(
        keccak(abi_encode(["uint256", "uint256"], [token_id, base_slot])), "big"
    )
    return int.from_bytes(
        keccak(abi_encode(["address", "uint256"], [owner, outer])), "big"
    )


def _find_erc1155_balance_slot(
    contract: str, token_id: int, owner: str, probe_amt: int
) -> int:
    """Probe slots 0..15 to find where ERC-1155 balances[id][owner] lives."""
    import json

    check_abi = json.dumps(
        [
            {
                "name": "balanceOf",
                "type": "function",
                "stateMutability": "view",
                "inputs": [
                    {"name": "owner", "type": "address"},
                    {"name": "id", "type": "uint256"},
                ],
                "outputs": [{"name": "", "type": "uint256"}],
            }
        ]
    )
    c = boa.loads_abi(check_abi).at(contract)
    for base in range(16):
        s = _erc1155_slot(base, token_id, owner)
        boa.env.set_storage(contract, s, probe_amt)
        if c.balanceOf(owner, token_id) == probe_amt:
            boa.env.set_storage(contract, s, 0)
            return base
        boa.env.set_storage(contract, s, 0)
    raise RuntimeError("Could not find ERC-1155 balance slot in slots 0-15")
