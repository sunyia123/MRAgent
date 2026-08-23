from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal


@dataclass(frozen=True)
class MethodFeatures:
    use_context_state: bool = True
    use_temporal_anchor: bool = True
    use_usage_rules: bool = True
    use_rule_conditions: bool = True
    expose_relation_claims: bool = True
    use_set_verifier: bool = True
    allow_relation_expansion: bool = True
    require_validated_rules: bool = False
    persist_rules: bool = True
    locale: Literal["zh-CN", "en-US"] = "en-US"

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


__all__ = ["MethodFeatures"]
