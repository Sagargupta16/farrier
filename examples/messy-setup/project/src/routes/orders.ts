export type Order = { id: string; cents: number };

export const listOrders = (): Order[] => [{ id: "o-1", cents: 1250 }];
