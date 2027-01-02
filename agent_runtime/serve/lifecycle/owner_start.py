"""What the chat owner's start does twice or for nothing, taken out from the eternia-harness plugin's registration.

A start loads every profile's plugins in turn, so what one profile costs is paid once for each agent. Nothing an agent
needs before its first turn is put off or skipped here: its secrets, hooks and policy are in place as before.
"""

from __future__ import annotations

import functools
import importlib
import logging
import os
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

from agent_runtime.chat_binding import loading_begins, loading_is_over
from agent_runtime.install_roots import runs_here
from agent_runtime.providers import ask_vertex_only_where_it_is_named, hand_out_openais_names_when_asked
from agent_runtime.reply_stream import one_writer_for_every_word
from agent_runtime.serve.lifecycle.chats_first import open_the_chats_before_the_engine
from agent_runtime.serve.lifecycle.files_replaced import hold_new_turns
from agent_runtime.serve.lifecycle.owner_folders import look_for_folders_once
from agent_runtime.serve.lifecycle.owner_held_once import hold_hermes_words_once, write_logs_with_small_buffers
from agent_runtime.serve.lifecycle.owner_loops import hold_what_eternia_has_not
from agent_runtime.serve.lifecycle.owner_model_list import hold_the_model_list_once
from agent_runtime.serve.lifecycle.owner_pipe import wait_at_the_pipe_until_somebody_comes
from agent_runtime.serve.lifecycle.owner_rest import let_the_owner_rest
from agent_runtime.serve.lifecycle.owner_token_memo import remember_counts_by_contents
from agent_runtime.serve.lifecycle.owner_sleep import sleep_until_told
from agent_runtime.serve.lifecycle.owner_tool_servers import take_chats_before_tool_servers
from agent_runtime.serve.lifecycle.stop_words import say_a_stop_plainly
from agent_runtime.serve.lifecycle.turns_stand_back import turns_stand_back
from agent_runtime.serve.lifecycle.turn_steps import name_a_turns_steps
from agent_runtime.store import modules_first_turns_loaded
from agent_runtime.vocabulary import one_reading, only_shown, or_leave, read_once, when_whole
from hermes_constants import hermes_home_key

__layer__ = "lanes"
__all__ = ["quicken_owner_start", "shorten_the_gateways_start"]

logger = logging.getLogger(__name__)


def quicken_owner_start() -> None:
    """Called at each profile's registration; each half takes hold once a process."""
    hand_out_openais_names_when_asked()
    when_whole("agent.bedrock_adapter", "amazon-metadata", or_leave(_ask_amazon_only_where_it_answers))
    when_whole("persistence.sqlite._state.dbfile", "one-look-at-a-time", or_leave(_look_for_lost_logs_in_turn))
    when_whole("tools.schemas", "one-look-at-what-is-there", or_leave(_look_once_for_one_list_of_tools))
    when_whole("hermes_cli.nous_account", "asked-once", or_leave(_ask_for_the_account_once))
    when_whole("hermes_cli.model_switch_providers", "vertex-named", or_leave(ask_vertex_only_where_it_is_named))
    when_whole("agent.model_metadata", "counts-by-contents", or_leave(remember_counts_by_contents))
    hold_the_model_list_once()
    when_whole("hermes_logging", "small-write-buffers", or_leave(write_logs_with_small_buffers))
    when_whole("agent.i18n", "words-once", or_leave(hold_hermes_words_once))
    when_whole("tui_gateway.transport", "one-writer", or_leave(one_writer_for_every_word))
    look_for_folders_once()
    turns_stand_back()
    name_a_turns_steps()


def _look_once_for_one_list_of_tools(schemas) -> None:
    """One list of an agent's tools is one question (``question_scope``): its checks share what they read."""
    compute = schemas._compute_tool_definitions
    if hasattr(compute, "__wrapped__"):  # each profile's registration calls this
        return

    @functools.wraps(compute)
    def in_one_reading(*args, **kwargs):
        with one_reading():
            return compute(*args, **kwargs)

    schemas._compute_tool_definitions = in_one_reading


def _ask_for_the_account_once(nous_account) -> None:
    """Whether web search may run is asked per way to search, each of which reads the whole store of sign-ins for the
    same account: fourteen times for one list of tools, a second of computing while a person waits for a chat."""
    ask = nous_account.get_nous_portal_account_info
    if hasattr(ask, "__wrapped__"):
        return

    @functools.wraps(ask)
    def once(**how):
        # A fresh answer is a fresh one. MUTATION: ask each time and test_one_list_of_tools_asks_for_the_account_once counts five.
        return ask(**how) if how else read_once(("nous account", hermes_home_key()), ask)

    nous_account.get_nous_portal_account_info = once


def shorten_the_gateways_start() -> None:
    """What of it lies in the gateway; put on with the rest of Eternia's part (``owner_whole``)."""
    from gateway import run, run_platform_reconcile, run_runtime, run_startup

    _leave_messaging_platforms_unread(run_platform_reconcile.GatewayPlatformReconcileMixin)
    hold_what_eternia_has_not(run)
    sleep_until_told()
    take_chats_before_tool_servers(run)
    open_the_chats_before_the_engine(run_runtime, run_startup.GatewayStartupMixin)
    _take_chats_before_the_engine_is_warm(run_startup.GatewayStartupMixin)
    let_the_owner_rest()
    hold_new_turns()
    say_a_stop_plainly()
    if os.name == "nt":
        when_whole("gateway.runtime_bootstrap_windows", "quiet-pipe", wait_at_the_pipe_until_somebody_comes)
    if runs_here("agent_runtime.messaging.platforms"):  # no phone connects a bot
        from agent_runtime.serve.lifecycle.eternia_open import eternia_is_open
        from agent_runtime.messaging import put_the_guard_on

        put_the_guard_on(eternia_is_open)
        when_whole("agent.process_bootstrap", "first-turn", _load_what_a_first_turn_needs)


def _take_chats_before_the_engine_is_warm(gateway) -> None:
    """Upstream keeps its door shut until the code of a turn is loaded, so that no messaging app's message meets half of
    it. An owner of chats writes a message down before its turn begins, and the turn loads what is missing itself: the
    warm-up begins where upstream begins it, and the door does not wait for its end."""
    from gateway.run_sessions_only import runner_sessions_only

    wait = gateway._await_startup_warmup
    if hasattr(wait, "__wrapped__"):
        return

    @functools.wraps(wait)
    async def unless_it_keeps_what_is_written(self) -> None:
        # MUTATION: drop the check and test_a_full_gateway_waits_for_its_engine opens cold.
        if not runner_sessions_only(self):
            await wait(self)

    gateway._await_startup_warmup = unless_it_keeps_what_is_written


def _leave_messaging_platforms_unread(gateway) -> None:
    """A sessions-only owner connects no messaging platform and refuses to reconcile one, yet its watcher's start loads
    every platform plugin on the loop that should be answering Eternia by then. A full gateway's starts as before."""
    from gateway.run_sessions_only import runner_sessions_only

    start = getattr(gateway, "_start_primary_platform_watch", None)
    if start is None or hasattr(start, "__wrapped__"):
        return

    @functools.wraps(start)
    async def unless_sessions_only(self) -> None:
        # MUTATION: drop the check and a full gateway in test_owner_start starts no platform watch.
        if not runner_sessions_only(self):
            await start(self)

    gateway._start_primary_platform_watch = unless_sessions_only


#: What the first turn of an owner loaded while its person waited, two seconds of it and more from a cold disk. Each
#: brings the rest with it. ``tui_gateway.contracts`` as a whole, as a request loads it: asked for by one of its parts,
#: this thread and the request each hold what the other waits for, and Python fails one of them.
#: Hermes' own small parts are not named here: ``modules_first_turns_loaded`` knows them. Upstream asks of each client
#: whether it is a test's, for which ``unittest.mock`` is loaded.
_A_FIRST_TURN_LOADS = (
    "agent_runtime.turn_run.authority_policy", "agent_runtime.turn_run.persona_runtime",
    "agent_runtime.turn_run.operator_turn_policy", "agent_runtime.turn_context.mission_chat_turn_context",
    "tui_gateway.contracts", "gateway.stream_consumer", "agent.agent_init", "agent.conversation_loop",
    "agent.chat_completion_helpers", "agent.title_generator", "agent.subagent_lifecycle", "httpcore", "truststore",
    "agent.anthropic_adapter", "openai.resources.chat.chat", "unittest.mock")
#: Loaded with them where an agent's model speaks that way: 16 MB and 230 modules that other owners do without.
_BY_THE_WAY_A_MODEL_SPEAKS = {"anthropic_messages": "anthropic.resources.messages",
                              "codex_responses": "openai.resources.responses.responses"}


def _what_the_agents_models_need() -> list[str]:
    """By the model each agent runs on, a chat's own pick aside: that chat's first turn loads its part itself.
    All of it where it cannot be told."""
    from agent_runtime.agent_readiness import agent_model_choice
    from agent_runtime.agents import AgentStore, PersonaInstanceStore
    from agent_runtime.providers import selected_api_mode

    try:
        personas = {persona.id: persona for persona in AgentStore().list_all()}
        agents = [(persona, None) for persona in personas.values()]
        agents += [(personas.get(copy.persona_id), copy) for copy in PersonaInstanceStore().scan_all().instances]
        runs = [agent_model_choice(persona, copy) for persona, copy in agents]
        ways = {each.api_mode or selected_api_mode(each.provider, each.model) for each in runs}
        return [part for way, part in _BY_THE_WAY_A_MODEL_SPEAKS.items() if way in ways]
    except Exception:
        logger.debug("how the agents' models speak could not be told", exc_info=True)
        return list(_BY_THE_WAY_A_MODEL_SPEAKS.values())


def _read_hermes_words() -> None:
    """A turn says what it does in them: a tenth of a second to read, once a process (``owner_held_once``)."""
    try:
        from agent.i18n import t

        # MUTATION: leave it out and test_a_first_turn_finds_hermes_words_read reads the file again.
        t("display.thinking_verbs")
    except Exception:
        logger.debug("Hermes' words were not read ahead of the first turn", exc_info=True)


def _load(name: str) -> None:
    try:
        importlib.import_module(name)
    except Exception:  # an optional library this install has not, or one the turn itself will name
        logger.debug("%s was not loaded ahead of the first turn", name, exc_info=True)


def _load_what_a_first_turn_needs(bootstrap) -> None:
    """Beside upstream's own warm-up of the OpenAI library, which begins once the owner takes chats and which nothing
    waits for. A turn that comes meanwhile loads as before."""
    warm = bootstrap.warm_openai_sdk
    if hasattr(warm, "__wrapped__"):
        return

    @functools.wraps(warm)
    def and_the_rest() -> None:
        from agent_runtime.observability import start_step

        with start_step("first turn preparation"), _told_when_over():
            warm()
            begun = time.monotonic()
            # MUTATION: load it always and test_anthropics_library_waits_for_an_agent_that_uses_it finds it unasked.
            for name in (*_A_FIRST_TURN_LOADS, *modules_first_turns_loaded()):
                _load(name)
            _read_hermes_words()
            # MUTATION: load them with the rest and test_other_agents_models_wait_for_a_message_on_its_way finds them first.
            with only_shown("what the agents' models need"):  # a message on its way loads its own model's part itself
                for name in _what_the_agents_models_need():
                    _load(name)
            logger.info("first turn's modules loaded in %.1fs", time.monotonic() - begun)

    loading_begins()
    bootstrap.warm_openai_sdk = and_the_rest


@contextmanager
def _told_when_over() -> Iterator[None]:
    try:
        yield
    finally:  # whatever could not be loaded, the turn itself names
        loading_is_over()


#: A look takes about 30 ms alone. One that hangs holds the others up no longer than this; they look as before then.
_TURN_WITHIN_S = 5.0


def _look_for_lost_logs_in_turn(dbfile) -> None:
    """Before a chat store opens, upstream looks through every process's open files for a deleted log of it. An owner
    opens all its agents' stores at once, and that many threads looking together each take ten times as long. In turn
    each still looks for itself, right before its own store opens."""
    look = dbfile.iter_deleted_sqlite_sidecar_holders
    if hasattr(look, "__wrapped__"):
        return
    turn = threading.Lock()

    @functools.wraps(look)
    def in_turn(db_path):
        # MUTATION: look without the turn and test_stores_that_open_together_look_in_turn_each_for_itself reddens.
        mine = turn.acquire(timeout=_TURN_WITHIN_S)
        try:
            return look(db_path)
        finally:
            if mine:
                turn.release()

    dbfile.iter_deleted_sqlite_sidecar_holders = in_turn


#: Where an Amazon machine hands its programs their sign-in. It answers there within a millisecond.
_AMAZON_METADATA = ("169.254.169.254", 80)
_ANSWERS_WITHIN_S = 0.3
_REMEMBERED_S = 60.0


def _ask_amazon_only_where_it_answers(adapter) -> None:
    """An owner whose main profile names no model looks for a sign-in everywhere, Amazon's machine address included:
    three times, two tries each, a second a try. Elsewhere nobody is there, so a short knock comes first. Where one
    answers, or the person named another address, Amazon's own lookup runs unchanged; every other sign-in is found
    as before."""
    # The port is looked at, not what machine this is: programs like aws-vault answer there on a laptop too.
    original = adapter._boto3_chain_has_credentials
    if hasattr(original, "__wrapped__"):
        return
    silent_until = 0.0

    @functools.wraps(original)
    def has_credentials(*, instance_metadata: bool = True) -> bool:
        nonlocal silent_until
        if instance_metadata and time.monotonic() >= silent_until:
            # MUTATION: skip the lookup without the knock and test_a_person_on_an_amazon_machine_keeps_its_sign_in reddens.
            if _metadata_answers():
                return original(instance_metadata=True)
            silent_until = time.monotonic() + _REMEMBERED_S
        return _signed_in_without_the_machine()

    adapter._boto3_chain_has_credentials = has_credentials


def _signed_in_without_the_machine() -> bool:
    """Upstream's question over the same chain with the machine address left out. Its own way to leave it out
    (``instance_metadata=False``) sets a session option botocore does not read, so the address was asked anyway."""
    try:
        import botocore.session

        session = botocore.session.get_session()
        session.get_component("credential_provider").remove("iam-role")
        found = session.get_credentials()
        found = found.get_frozen_credentials() if found is not None else None
        return bool(found and found.access_key)
    except Exception:  # as upstream: a chain that cannot be read holds no sign-in
        return False


def _metadata_answers() -> bool:
    try:
        import botocore.session

        named = botocore.session.get_session().get_config_variable
        if named("ec2_metadata_service_endpoint") or named("ec2_metadata_service_endpoint_mode"):
            return True
    except Exception:  # Amazon's own lookup meets the same and says so its way
        return True
    with socket.socket() as knock:
        knock.settimeout(_ANSWERS_WITHIN_S)
        return knock.connect_ex(_AMAZON_METADATA) == 0
