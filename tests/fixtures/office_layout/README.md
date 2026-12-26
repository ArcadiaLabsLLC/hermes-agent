# Office placement cases

`cases.json` says where an agent or a desk goes when nobody pointed at a spot: `runtime.agent.create` or
`harness agent create` with no position. Hermes decides that alone, in `agent_runtime/office/layout_policy.py`;
`tests/agent_runtime/test_office_layout_policy.py` holds the policy to these cases and to `MANIFEST.sha256`, which pins
the file's bytes.

Eternia keeps no copy: it sends no position and shows the one Hermes answers.

## Shape

```jsonc
{
  "schema_version": 1,
  "tolerance": 0.0001,
  "constants": { "origin_x": 0.0, ... },    // every constant of the policy, by name
  "cases": [
    {
      "name": "occupied_origin_steps_up_one_full_row",
      "why": "...",                          // what the case defends
      "kind": "agent" | "desk",              // folder and lane follow from it
      "folder": "Agents",                    // only items of this folder block
      "lane_offset": [0.0, 0.0],             // desks sit 0.7 off the agents' grid
      "items": [                             // what stands there already
        { "item_id": "a0", "kind": "agent", "folder": "Agents",
          "position": [0.0, 0.0], "hidden": false }
      ],
      "expected": [0.0, -3.0]                // the slot
    }
  ]
}
```

The scan starts at the world origin and goes up the screen (minus y) before it goes sideways, and returns the first
free slot.

## What is easy to get wrong

- **`hidden` is Eternia's own view state**: Hermes has no such field, and a hidden item still occupies its slot
  (`hidden_item_blocks`).
- **A blank `folder` means the kind's default folder.** `office/normalize.py` fills it when it writes, but an older row,
  or an actor file adopted from a teammate (`realm_families/office_sync.py::apply_office_pull`), can still hold `""`.
- **Compare with the tolerance, never exactly**: the expected slots are rounded, and the grid's spacings add up in
  floating point.
- **An item exactly at the occupancy radius does not block** (`<`, not `<=`): `boundary_item_at_exact_radius`.
- **The two spacings come from what the map draws**, a figure with its name: the sums stand beside them in the policy.

## Changing it

The cases are written by hand, on purpose: a generator that ran the policy would copy its faults. Edit `cases.json`,
renew the digest in `MANIFEST.sha256`, run the test. **A new constant needs a case that moves when the constant moves**
(`test_moving_a_constant_moves_at_least_one_case`).
