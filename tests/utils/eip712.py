"""EIP-712 off-chain hashing and signing utilities for PMPool tests."""

from dataclasses import dataclass
from eth_utils import keccak
from eth_abi import encode as abi_encode
from eth_keys import keys as eth_keys

# ---------------------------------------------------------------------------
# Type hashes (must match EIP712.vy constants exactly)
# ---------------------------------------------------------------------------

LOAN_REQUEST_TYPEHASH = keccak(
    b"LoanRequest(uint256 loanAmount,uint256[] colTokenIds,uint256[] colTokenAmounts,"
    b"address loanToken,address borrower,uint32 maturity,uint32 requestExpiry,uint256 nonce)"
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
# Domain separator
# ---------------------------------------------------------------------------


def domain_separator(
    contract_address: str, chain_id: int, name: str, version: str
) -> bytes:
    name_hash = keccak(abi_encode(["string"], [name]))
    version_hash = keccak(abi_encode(["string"], [version]))
    return keccak(
        abi_encode(
            ["bytes32", "bytes32", "bytes32", "uint256", "address"],
            [
                EIP712_DOMAIN_TYPEHASH,
                name_hash,
                version_hash,
                chain_id,
                contract_address,
            ],
        )
    )


# ---------------------------------------------------------------------------
# Struct hash builders
# ---------------------------------------------------------------------------


def loan_request_struct_hash(
    loan_amount: int,
    col_token_ids: list[int],
    col_token_amounts: list[int],
    loan_token: str,
    borrower: str,
    maturity: int,
    request_expiry: int,
    nonce: int,
) -> bytes:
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
                keccak(abi_encode(["uint256[]"], [col_token_ids])),
                keccak(abi_encode(["uint256[]"], [col_token_amounts])),
                loan_token,
                borrower,
                maturity,
                request_expiry,
                nonce,
            ],
        )
    )


def loan_quote_struct_hash(
    loan_request_hash: bytes, interest_rate: int, quote_expiry: int
) -> bytes:
    return keccak(
        abi_encode(
            ["bytes32", "bytes32", "uint48", "uint32"],
            [LOAN_QUOTE_TYPEHASH, loan_request_hash, interest_rate, quote_expiry],
        )
    )


def quote_acceptance_struct_hash(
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


def hash_typed_data(domain_sep: bytes, struct_hash: bytes) -> bytes:
    return keccak(b"\x19\x01" + domain_sep + struct_hash)


# ---------------------------------------------------------------------------
# Signing
# ---------------------------------------------------------------------------


def sign(digest: bytes, private_key) -> bytes:
    """Sign a 32-byte digest, returning a 65-byte (r, s, v) signature."""
    pk = eth_keys.PrivateKey(bytes(private_key))
    sig = pk.sign_msg_hash(digest)
    return sig.r.to_bytes(32, "big") + sig.s.to_bytes(32, "big") + bytes([sig.v])


# ---------------------------------------------------------------------------
# High-level: build all three signatures for a create_loan call
# ---------------------------------------------------------------------------


@dataclass
class LoanSignatures:
    req_sig: bytes
    quote_sig: bytes
    accept_sig: bytes
    req_struct_hash: bytes


def build_loan_signatures(
    *,
    domain_sep: bytes,
    loan_amount: int,
    col_token_ids: list[int],
    col_token_amounts: list[int],
    loan_token: str,
    borrower_address: str,
    borrower_key,
    lender_address: str,
    lender_key,
    maturity: int,
    request_expiry: int,
    quote_expiry: int,
    accept_expiry: int,
    interest_rate: int,
    nonce: int = 0,
) -> LoanSignatures:
    req_hash = loan_request_struct_hash(
        loan_amount,
        col_token_ids,
        col_token_amounts,
        loan_token,
        borrower_address,
        maturity,
        request_expiry,
        nonce,
    )
    req_sig = sign(hash_typed_data(domain_sep, req_hash), borrower_key)

    quote_hash = loan_quote_struct_hash(req_hash, interest_rate, quote_expiry)
    quote_sig = sign(hash_typed_data(domain_sep, quote_hash), lender_key)

    accept_hash = quote_acceptance_struct_hash(
        req_hash, lender_address, interest_rate, accept_expiry
    )
    accept_sig = sign(hash_typed_data(domain_sep, accept_hash), borrower_key)

    return LoanSignatures(
        req_sig=req_sig,
        quote_sig=quote_sig,
        accept_sig=accept_sig,
        req_struct_hash=req_hash,
    )
