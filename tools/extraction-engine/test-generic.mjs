// Synthetic smoke test for validators (no private fixtures).
import { parseMoney, parsePeriod } from "./src/validate.js";
import assert from "node:assert";
assert.equal(typeof parseMoney, "function");
assert.equal(typeof parsePeriod, "function");
const { field, lowField, highField, isLabelish } = await import("./src/fields.js");
assert.equal(field("x","extract","high","l",1).confidence,"high");
assert.equal(lowField("anchor-miss").value,null);
assert.equal(highField(1,"l").candidates,1);
assert.equal(isLabelish("被保險人："),true);
console.log("PASS validators + fields import without dict.js");
