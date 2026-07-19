# Adoption Kit

`boardctl adoption-kit` writes a small handoff bundle for teams introducing Agent Kanban into a repository.

```bash
boardctl adoption-kit
```

The default output is:

```text
.agent-board/reports/adoption-kit/
├── README.md
├── first-run-checklist.md
└── recommended-config.yml
```

Use a custom output directory when you want to commit the bundle into project documentation:

```bash
boardctl adoption-kit --output docs/agent-kanban-adoption
```

The bundle is intentionally small. It is meant to help a maintainer run the first controlled agent execution without reading the whole documentation set.
