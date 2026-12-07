# gama-agent

The guarded GAMA-L stack in one install: `gama-l` (the language) plus `gama-decision-os`
(the decision gate that every agent tool call passes through).

```bash
pip install gama-agent
gama-agent doctor
gama-agent run invoice.gm
```

`doctor` reports the installed versions, whether the gate answers, and whether a model endpoint is
configured. `run` is the normal language runner, so anything in the GAMA-L specification applies
unchanged; the agent layer is described in `gama-l`'s `SPEC_AGENT.md`.
