---
name: deploy
description: Deploys shop-api to staging or production. Use when the user says "deploy", "ship it to staging" or "roll back the deploy".
---

# deploy

1. Read [references/environments.md](references/environments.md) for the hosts.
2. Staging: `pnpm run build`, then push the `staging` branch.
3. Production: only after the user names it and says yes in this conversation.
4. Roll back by pushing the previous tag to the same branch.
