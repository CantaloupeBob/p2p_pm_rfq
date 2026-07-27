# pragma version ^0.4.3
# @license MIT

import Types

SECP256K1N_DIV_2: constant(
    bytes32
) = 0x7fffffffffffffffffffffffffffffff5d576e7357a4501ddfe92f46681b20a0

EIP712_DOMAIN_TYPEHASH: constant(bytes32) = keccak256(
    b"EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"
)
LOAN_REQUEST_TYPEHASH: constant(bytes32) = keccak256(
    b"LoanRequest(uint256 loanAmount,uint256[] colTokenIds,uint256[] colTokenAmounts,address loanToken,address borrower,uint32 maturity,uint32 requestExpiry,uint256 nonce)"
)
LOAN_QUOTE_TYPEHASH: constant(bytes32) = keccak256(
    b"LoanQuote(bytes32 loanRequestHash,uint48 interestRate,uint32 quoteExpiry)"
)
QUOTE_ACCEPTANCE_TYPEHASH: constant(bytes32) = keccak256(
    b"QuoteAcceptance(bytes32 loanRequestHash,address lender,uint48 interestRate,uint32 acceptExpiry)"
)

NAME_HASH: immutable(bytes32)
VERSION_HASH: immutable(bytes32)
DOMAIN_SEPARATOR: immutable(bytes32)

nonces: public(HashMap[address, uint256])


@deploy
def __init__(name: String[32], version: String[32]):
    NAME_HASH = keccak256(abi_encode(name))
    VERSION_HASH = keccak256(abi_encode(version))
    DOMAIN_SEPARATOR = keccak256(
        abi_encode(
            EIP712_DOMAIN_TYPEHASH,
            NAME_HASH,
            VERSION_HASH,
            chain.id,
            self,
        )
    )


@internal
def _verify_lender_signature(
    terms: Types.LoanTerms,
    loan_req_hash: bytes32,
    quote_expiry: uint32,
    signature: Bytes[65],
):
    assert convert(block.timestamp, uint32) < quote_expiry, "Quote expired"

    struct_hash: bytes32 = keccak256(
        abi_encode(
            LOAN_QUOTE_TYPEHASH,
            loan_req_hash,
            terms.interestRate,
            quote_expiry,
        )
    )
    digest: bytes32 = self._hash_typed_data(struct_hash)
    recovered: address = self._recover_signer(digest, signature)
    assert recovered == terms.lender, "Incorrect lender signature"


@internal
def _verify_borrower_signatures(
    terms: Types.LoanTerms,
    loan_req_sig: Bytes[65],
    loan_accept_sig: Bytes[65],
    request_expiry: uint32,
    accept_expiry: uint32,
) -> bytes32:
    current_nonce: uint256 = self.nonces[terms.borrower]
    self.nonces[terms.borrower] = current_nonce + 1

    assert convert(block.timestamp, uint32) < request_expiry, "Request expired"

    req_struct_hash: bytes32 = keccak256(
        abi_encode(
            LOAN_REQUEST_TYPEHASH,
            terms.loanAmount,
            keccak256(abi_encode(terms.colTokenIds)),
            keccak256(abi_encode(terms.colTokenAmounts)),
            terms.loanToken,
            terms.borrower,
            terms.maturity,
            request_expiry,
            current_nonce,
        )
    )
    req_digest: bytes32 = self._hash_typed_data(req_struct_hash)
    req_recovered: address = self._recover_signer(req_digest, loan_req_sig)
    assert req_recovered == terms.borrower, "Incorrect loan request signature"
    assert (
        convert(block.timestamp, uint32) < accept_expiry
    ), "Acceptance expired"

    accept_struct_hash: bytes32 = keccak256(
        abi_encode(
            QUOTE_ACCEPTANCE_TYPEHASH,
            req_struct_hash,
            terms.lender,
            terms.interestRate,
            accept_expiry,
        )
    )
    accept_digest: bytes32 = self._hash_typed_data(accept_struct_hash)
    accept_recovered: address = self._recover_signer(
        accept_digest, loan_accept_sig
    )
    assert accept_recovered == terms.borrower, "Incorrect acceptance signature"

    return req_struct_hash


@internal
@view
def _domain_separator() -> bytes32:
    return DOMAIN_SEPARATOR


@internal
@view
def _hash_typed_data(struct_hash: bytes32) -> bytes32:
    return keccak256(
        concat(
            b"\x19\x01",
            self._domain_separator(),
            struct_hash,
        )
    )


@internal
@pure
def _recover_signer(digest: bytes32, signature: Bytes[65]) -> address:
    assert len(signature) == 65, "Invalid signature"

    r: bytes32 = extract32(signature, 0, output_type=bytes32)
    s: bytes32 = extract32(signature, 32, output_type=bytes32)
    v: uint256 = convert(slice(signature, 64, 1), uint256)

    assert convert(s, uint256) <= convert(SECP256K1N_DIV_2, uint256)

    if v < 27:
        v += 27

    assert v == 27 or v == 28, "Invalid signature"

    return ecrecover(
        digest,
        convert(v, uint8),
        r,
        s,
    )
