import { createServer } from "node:http";
import { listOrders } from "./routes/orders.ts";

createServer((req, res) => {
  if (req.url === "/orders") {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify(listOrders()));
    return;
  }
  res.statusCode = 404;
  res.end();
}).listen(4000);
