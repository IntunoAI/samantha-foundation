"""Entity framework — the generic mechanisms that make an AI read as present.

Your entity's identity, appearance, and personality are defined in
`entity/config.yaml` (see `foundation.core.entity_config.load_entity_config`).
This module provides the mechanisms: memory, heartbeat, sleep cycles,
dreams, salience, consequences, erosion, foraging, network observation.
"""

from foundation.entity.agent import EntityAgent

__all__ = ["EntityAgent"]
