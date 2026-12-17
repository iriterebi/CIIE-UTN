"""Capabilities fijas del driver dummy (conocidas desde el arranque)."""

from contract.commands import KnownCapabilities, LiteralCommandDescriptor, ToggleCommandDescriptor

DUMMY_CAPABILITIES = KnownCapabilities(
    kind="dummy",
    commands=[
        LiteralCommandDescriptor(command="restart"),
        ToggleCommandDescriptor(
            meta_name="play",
            true=LiteralCommandDescriptor(command="start"),
            false=LiteralCommandDescriptor(command="stop"),
        ),
    ],
)
