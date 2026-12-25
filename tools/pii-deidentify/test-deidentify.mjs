// Standalone synthetic test (original full suite depends on private app
// modules and is excluded; see README boundary).
import assert from "node:assert";
import { execFileSync } from "node:child_process";
import { writeFileSync, readFileSync } from "node:fs";
const items = [
  {str:"姓名：王小明",x:0,y:0,x2:90,y2:10,page:1},
  {str:"身分證字號：A123456789",x:0,y:20,x2:180,y2:30,page:1},
  {str:"手機：0912-345-678",x:0,y:40,x2:160,y2:50,page:1},
  {str:"姓名：王小明",x:0,y:60,x2:90,y2:70,page:1},
];
writeFileSync("/tmp/deid-in.json", JSON.stringify({items}));
execFileSync("python3",["./deidentify_samples.py","/tmp/deid-in.json","/tmp/deid-out.json"]);
const out = JSON.parse(readFileSync("/tmp/deid-out.json","utf8")).items.map(i=>i.str);
assert.ok(!out.join(" ").includes("王小明"), out);
assert.ok(!out.join(" ").includes("A123456789"), out);
assert.ok(!out.join(" ").includes("0912"), out);
assert.equal(out[0], out[3], "same original -> same fake");
console.log("PASS deidentify synthetic", out);
