import pytest
import boa
from eth_account import Account
from eth_utils import keccak
from eth_abi import encode as abi_encode
from eth_keys import keys as eth_keys


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

NAME = "PMPool"
VERSION = "1"


def deploy_eip712():
    """Deploy a thin wrapper around EIP712 that exposes internal functions."""
    return boa.loads(
        """
# pragma version ^0.4.3
import EIP712
initializes: EIP712

@deploy
def __init__(name: String[32], version: String[32]):
    EIP712.__init__(name, version)

@view
@external
def domain_separator() -> bytes32:
    return EIP712._domain_separator()

@view
@external
def hash_typed_data(struct_hash: bytes32) -> bytes32:
    return EIP712._hash_typed_data(struct_hash)

@external
def recover_signer(digest: bytes32, signature: Bytes[65]) -> address:
    return EIP712._recover_signer(digest, signature)
""",
        NAME,
        VERSION,
    )


# Pre-compute expected typehashes in Python so we can assert against the
# Vyper constants without having to expose them via an external getter.

LOAN_REQUEST_TYPEHASH = keccak(
    b"LoanRequest(uint256 loanAmount,uint256[] colTokenIds,uint256[] colTokenAmounts,address loanToken,address borrower,uint32 maturity,uint32 requestExpiry,uint256 nonce)"
)

LOAN_QUOTE_TYPEHASH = keccak(
    b"LoanQuote(bytes32 loanRequestHash,uint48 interestRate,uint32 quoteExpiry)"
)

QUOTE_ACCEPTANCE_TYPEHASH = keccak(
    b"QuoteAcceptance(bytes32 loanRequestHash,address lender,uint48 interestRate,uint32 acceptExpiry)"
)

EIP712_DOMAIN_TYPEHASH = keccak(
    b"EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def eip712():
    return deploy_eip712()


@pytest.fixture(scope="module")
def signer_account():
    return Account.from_key(
        "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"
    )


# ---------------------------------------------------------------------------
# domain_separator tests
# ---------------------------------------------------------------------------


def test_domain_separator_is_bytes32(eip712):
    """domain_separator() returns a non-zero 32-byte value."""
    sep = eip712.domain_separator()
    assert isinstance(sep, bytes)
    assert len(sep) == 32
    assert sep != b"\x00" * 32


def test_domain_separator_includes_contract_address(eip712):
    """Re-computing the domain separator off-chain must match the contract."""
    # Vyper: keccak256(abi_encode(name)) -- abi_encode on a String produces dynamic ABI encoding
    name_hash = keccak(abi_encode(["string"], [NAME]))
    version_hash = keccak(abi_encode(["string"], [VERSION]))
    chain_id = boa.loads(
        "# pragma version ^0.4.3\n@view\n@external\ndef chain_id() -> uint256:\n    return chain.id"
    ).chain_id()
    contract_addr = eip712.address

    expected = keccak(
        abi_encode(
            ["bytes32", "bytes32", "bytes32", "uint256", "address"],
            [
                EIP712_DOMAIN_TYPEHASH,
                name_hash,
                version_hash,
                chain_id,
                contract_addr,
            ],
        )
    )
    assert eip712.domain_separator() == expected


# ---------------------------------------------------------------------------
# hash_typed_data tests
# ---------------------------------------------------------------------------


def _make_loan_request_struct_hash(
    loan_amount: int,
    col_token_ids: list[int],
    col_token_amounts: list[int],
    loan_token: str,
    borrower: str,
    maturity: int,
    request_expiry: int,
    nonce: int,
) -> bytes:
    col_ids_hash = keccak(abi_encode(["uint256[]"], [col_token_ids]))
    col_amounts_hash = keccak(abi_encode(["uint256[]"], [col_token_amounts]))
    return keccak(
        abi_encode(
            [
                "bytes32",
                "uint256",
                "bytes32",
                "bytes32",
                "address",
                "address",
                "uint32",
                "uint32",
                "uint256",
            ],
            [
                LOAN_REQUEST_TYPEHASH,
                loan_amount,
                col_ids_hash,
                col_amounts_hash,
                loan_token,
                borrower,
                maturity,
                request_expiry,
                nonce,
            ],
        )
    )


def _make_loan_quote_struct_hash(
    loan_request_hash: bytes, interest_rate: int, quote_expiry: int
) -> bytes:
    return keccak(
        abi_encode(
            ["bytes32", "bytes32", "uint48", "uint32"],
            [LOAN_QUOTE_TYPEHASH, loan_request_hash, interest_rate, quote_expiry],
        )
    )


def _make_quote_acceptance_struct_hash(
    loan_request_hash: bytes, lender: str, interest_rate: int, accept_expiry: int
) -> bytes:
    return keccak(
        abi_encode(
            ["bytes32", "bytes32", "address", "uint48", "uint32"],
            [
                QUOTE_ACCEPTANCE_TYPEHASH,
                loan_request_hash,
                lender,
                interest_rate,
                accept_expiry,
            ],
        )
    )


def test_hash_typed_data_loan_request(eip712):
    """hash_typed_data produces correct EIP-191 digest for a LoanRequest."""
    struct_hash = _make_loan_request_struct_hash(
        loan_amount=1_000 * 10**18,
        col_token_ids=[1, 2],
        col_token_amounts=[500, 500],
        loan_token="0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",
        borrower="0x70997970C51812dc3A010C7d01b50e0d17dc79C8",
        maturity=4000000000,
        request_expiry=4000000500,
        nonce=0,
    )
    expected = keccak(b"\x19\x01" + eip712.domain_separator() + struct_hash)
    assert eip712.hash_typed_data(struct_hash) == expected


def test_hash_typed_data_loan_quote(eip712):
    """hash_typed_data produces correct EIP-191 digest for a LoanQuote."""
    loan_request_hash = _make_loan_request_struct_hash(
        loan_amount=500 * 10**18,
        col_token_ids=[3],
        col_token_amounts=[100],
        loan_token="0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",
        borrower="0x70997970C51812dc3A010C7d01b50e0d17dc79C8",
        maturity=4000000000,
        request_expiry=4000000500,
        nonce=0,
    )
    struct_hash = _make_loan_quote_struct_hash(
        loan_request_hash, interest_rate=500, quote_expiry=4000001000
    )
    expected = keccak(b"\x19\x01" + eip712.domain_separator() + struct_hash)
    assert eip712.hash_typed_data(struct_hash) == expected


def test_hash_typed_data_quote_acceptance(eip712):
    """hash_typed_data produces correct EIP-191 digest for a QuoteAcceptance."""
    loan_request_hash = _make_loan_request_struct_hash(
        loan_amount=500 * 10**18,
        col_token_ids=[3],
        col_token_amounts=[100],
        loan_token="0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",
        borrower="0x70997970C51812dc3A010C7d01b50e0d17dc79C8",
        maturity=4000000000,
        request_expiry=4000000500,
        nonce=0,
    )
    struct_hash = _make_quote_acceptance_struct_hash(
        loan_request_hash=loan_request_hash,
        lender="0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC",
        interest_rate=250,
        accept_expiry=4000001000,
    )
    expected = keccak(b"\x19\x01" + eip712.domain_separator() + struct_hash)
    assert eip712.hash_typed_data(struct_hash) == expected


# ---------------------------------------------------------------------------
# recover_signer tests
# ---------------------------------------------------------------------------


def _sign(digest: bytes, private_key) -> bytes:
    # eth_account >= 0.9 removed signHash; use eth_keys directly
    # Format: r (32 bytes) + s (32 bytes) + v (1 byte, value 0 or 1)
    # Vyper's recover_signer adds 27 if v < 27
    pk = eth_keys.PrivateKey(bytes(private_key))
    sig = pk.sign_msg_hash(digest)
    return sig.r.to_bytes(32, "big") + sig.s.to_bytes(32, "big") + bytes([sig.v])


def test_recover_signer_loan_request(eip712, signer_account):
    """recover_signer returns correct address for a signed LoanRequest digest."""
    struct_hash = _make_loan_request_struct_hash(
        loan_amount=1_000 * 10**18,
        col_token_ids=[1, 2],
        col_token_amounts=[500, 500],
        loan_token="0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",
        borrower=signer_account.address,
        maturity=4000000000,
        request_expiry=4000000500,
        nonce=0,
    )
    digest = eip712.hash_typed_data(struct_hash)
    sig = _sign(digest, signer_account.key)
    assert eip712.recover_signer(digest, sig) == signer_account.address


def test_recover_signer_loan_quote(eip712, signer_account):
    """recover_signer returns correct address for a signed LoanQuote digest."""
    loan_request_hash = _make_loan_request_struct_hash(
        loan_amount=500 * 10**18,
        col_token_ids=[3],
        col_token_amounts=[100],
        loan_token="0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",
        borrower=signer_account.address,
        maturity=4000000000,
        request_expiry=4000000500,
        nonce=0,
    )
    struct_hash = _make_loan_quote_struct_hash(
        loan_request_hash, interest_rate=500, quote_expiry=4000001000
    )
    digest = eip712.hash_typed_data(struct_hash)
    sig = _sign(digest, signer_account.key)
    assert eip712.recover_signer(digest, sig) == signer_account.address


def test_recover_signer_quote_acceptance(eip712, signer_account):
    """recover_signer returns correct address for a signed QuoteAcceptance digest."""
    loan_request_hash = _make_loan_request_struct_hash(
        loan_amount=500 * 10**18,
        col_token_ids=[3],
        col_token_amounts=[100],
        loan_token="0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",
        borrower=signer_account.address,
        maturity=4000000000,
        request_expiry=4000000500,
        nonce=0,
    )
    struct_hash = _make_quote_acceptance_struct_hash(
        loan_request_hash=loan_request_hash,
        lender=signer_account.address,
        interest_rate=250,
        accept_expiry=4000001000,
    )
    digest = eip712.hash_typed_data(struct_hash)
    sig = _sign(digest, signer_account.key)
    assert eip712.recover_signer(digest, sig) == signer_account.address
