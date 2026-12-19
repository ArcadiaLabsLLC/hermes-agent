"""Issue a real phone grant for dispatcher fixtures that exercise the computer arm."""
from dataclasses import replace

from agent_runtime.install_roots import roots
from agent_runtime.peer_calls.reverse_lane import grants
from agent_runtime.serve import RpcContext
from agent_runtime.vocabulary import CALLER_COMPUTER


def caller_context(caller, *, account="a" * 64, **options):
    if caller.kind != CALLER_COMPUTER or caller.computer_grant != grants.GRANT_ACCOUNT:
        return RpcContext(caller=caller, **options)

    def signed_in():
        return account

    root = roots.store_root()
    credential = grants.grant_computer(root, computer_install_id="desktop", pairing_device_id="dev-phone",
                                       computer_machine_id="mach_desktop", phone_account_scope=signed_in)
    binding = grants.bind_computer(root, grants.lookup_grant(root, credential.computer_id), signed_in)
    return RpcContext(caller=replace(caller, computer_id=credential.computer_id), computer_binding=binding, **options)
