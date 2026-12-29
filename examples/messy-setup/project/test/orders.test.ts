import { expect, test } from "vitest";
import { listOrders } from "../src/routes/orders.ts";

test("orders carry whole cents", () => {
  expect(Number.isInteger(listOrders()[0].cents)).toBe(true);
});
