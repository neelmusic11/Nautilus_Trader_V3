# -------------------------------------------------------------------------------------------------
#  Copyright (C) 2015-2026 Nautech Systems Pty Ltd. All rights reserved.
#  https://nautechsystems.io
#
#  Licensed under the GNU Lesser General Public License Version 3.0 (the "License");
#  You may not use this file except in compliance with the License.
#  You may obtain a copy of the License at https://www.gnu.org/licenses/lgpl-3.0.en.html
#
#  Unless required by applicable law or agreed to in writing, software
#  distributed under the License is distributed on an "AS IS" BASIS,
#  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#  See the License for the specific language governing permissions and
#  limitations under the License.
# -------------------------------------------------------------------------------------------------

from __future__ import annotations

from nautilus_trader.common.config import NautilusConfig


class RiskEngineConfig(NautilusConfig, frozen=True):
    """
    Configuration for ``RiskEngine`` instances.

    Parameters
    ----------
    bypass : bool, default False
        If True, then will bypass all pre-trade risk checks and rate limits (will still check for duplicate IDs).
    max_order_submit_rate : str, default 100/00:00:01
        The maximum rate of submit order commands per timedelta.
    max_order_submit_safety_rate : str, default 50/00:00:01
        Phase I (I-1b): the rate for the dedicated never-drop BUFFERING lane used
        by "safety"-tagged protective/exit orders (hard_floor stops, force_exit /
        reduce-only closes). Over-rate safety orders are BUFFERED then drained
        (never denied), but still rate-limited to this cap so a runaway cannot
        trigger a venue rate-limit (-1003).
    max_order_modify_rate : str, default 100/00:00:01
        The maximum rate of modify order commands per timedelta.
    max_notional_per_order : dict[str, int], default empty dict
        The maximum notional value of an order per instrument ID.
        The value should be a valid decimal format.
    throttle_exempt_reduce_only : bool, default False
        Phase I (I-1b): when True, reduce_only orders also take the never-drop
        safety lane even without the "safety" tag (futures interim; the tag is the
        primary discriminator and additionally covers spot stops, which cannot be
        reduce_only). Independent of ``bypass`` (which must remain False in live).
    safety_backlog_warning_threshold : int, default 50
        Safety lane backlog size at which a warning is emitted.
    safety_backlog_critical_threshold : int, default 100
        Safety lane backlog size at which a critical operator alert is emitted.
    safety_backlog_max_threshold : int, default 250
        Safety lane backlog size at which escalation controls activate.
    safety_backlog_block_non_safety_at_max : bool, default True
        If True, new non-safety submits are rejected while the safety backlog is
        at or above ``safety_backlog_max_threshold``.
    debug : bool, default False
        If debug mode is active (will provide extra debug logging).

    """

    bypass: bool = False
    max_order_submit_rate: str = "100/00:00:01"
    max_order_submit_safety_rate: str = "50/00:00:01"
    max_order_modify_rate: str = "100/00:00:01"
    max_notional_per_order: dict[str, int] = {}
    throttle_exempt_reduce_only: bool = False
    safety_backlog_warning_threshold: int = 50
    safety_backlog_critical_threshold: int = 100
    safety_backlog_max_threshold: int = 250
    safety_backlog_block_non_safety_at_max: bool = True
    debug: bool = False
