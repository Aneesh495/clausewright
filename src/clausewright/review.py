"""Sealed review packets and detached qualified-review attestations."""
from dataclasses import dataclass
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .demo import write_json
from .model import DraftError, canonical, digest


@dataclass(frozen=True)
class BlindedReview:
    packet: dict
    index: dict


def make_packet(records, source, inputs) -> BlindedReview:
    examples, mapping = [], {}
    for record in records:
        draft = record["draft"]
        # Do not disclose variant name, expectations, gate classification or oracle output.
        label = digest([source, record["id"], draft["revision_id"]])[:16]
        examples.append({"id": label, "facts": record["case"], "issues": draft["issues"],
                         "clauses": draft["clauses"], "sources": draft["sources"]})
        mapping[label] = record["id"]
    payload = {"schema_version": 1, "source": source, "locked_inputs": inputs,
               "examples": sorted(examples, key=lambda example: example["id"])}
    return BlindedReview({**payload, "packet_id": digest(payload)}, mapping)


def check_attestation(packet, envelope, roster):
    """Verify content and trust in an explicit, operator-verified roster."""
    try:
        payload = envelope["payload"]
        reviewer = roster[payload["reviewer_id"]]
        packet_id = digest({key: value for key, value in packet.items() if key != "packet_id"})
        if packet_id != packet["packet_id"] or payload["packet_id"] != packet_id:
            raise ValueError("packet identity")
        if not reviewer["verified_qualification"] or not reviewer["jurisdictions"]:
            raise ValueError("unverified qualifications")
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(reviewer["key"]))
        key.verify(bytes.fromhex(envelope["signature"]), canonical(payload))
        examples = {item["id"]: item for item in packet["examples"]}
        findings = payload["findings"]
        seen = set()
        for finding in findings:
            label = finding["id"]
            if label in seen or examples[label]["facts"].get("jurisdiction") not in reviewer["jurisdictions"]:
                raise ValueError("duplicate finding or scope mismatch")
            if finding["outcome"] not in {"supported", "blocked", "changes-needed"} or not finding["note"].strip():
                raise ValueError("invalid finding")
            seen.add(label)
        if not seen:
            raise ValueError("empty review")
        return {"reviewer": payload["reviewer_id"], "packet": packet_id, "reviewed": len(seen),
                "outcomes": {result: sum(item["outcome"] == result for item in findings)
                             for result in ("supported", "blocked", "changes-needed")}}
    except (InvalidSignature, ValueError, TypeError, KeyError, AttributeError) as error:
        raise DraftError("review-attestation", "Review signature, scope, packet or roster is invalid") from error
