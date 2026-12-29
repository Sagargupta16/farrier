# shop-api

This is a TypeScript project. It uses TypeScript. The source code is in the `src` folder and the tests are in the `test` folder.

## Rules

- IMPORTANT: You MUST ALWAYS run `npm run test` before every commit. NEVER skip this step.
- ALWAYS write clean, readable, maintainable code.
- Money is stored in whole cents, never as a float.
- NEVER touch the orders table in production without asking first.
- IMPORTANT: The API contract is described in `src/routes/contract.ts`. ALWAYS read it first.
- CRITICAL: Be thorough. Double-check everything. Verify again before you answer.
- Use npm for everything: `npm install`, `npm run dev`.
- Never commit the `.env` file, it holds the payment keys.

## History

On 2026-03-14 we had an incident where the agent rounded a refund to a float and a customer was refunded 12.499999 instead of 12.50. This was fixed in PR #41 by Dana. On 2026-04-02 it happened again in the invoice export (PR #57). Because of this, all amounts are integers now.

On 2026-05-20 the agent ran the migration against production by mistake. We restored the backup the same day. It took three hours.

## Commands

- Start: `npm run dev` (port 4000)
- IMPORTANT: You MUST ALWAYS run `npm run test` before every commit. NEVER skip this step.
- Migrations: `npm run db:migrate`, only against the local database
