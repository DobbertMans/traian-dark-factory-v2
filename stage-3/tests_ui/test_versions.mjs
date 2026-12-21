// Run with: node tests_ui/test_versions.mjs  (from stage-2/)
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const source = readFileSync(new URL("../app/static/js/versions.js", import.meta.url), "utf8");
const { compareVersions, slotsUsed } = await import(`data:text/javascript,${encodeURIComponent(source)}`);

// Each list is strictly increasing under the specification's rules.
const ascending = {
  plain: ["0.0.1", "1.2.0", "1.9.0", "1.10.0"],
  wren: ["1.4.0-alpha", "1.4.0-alpha.beta", "1.4.0-alpha.1", "1.4.0-beta", "1.4.0-2", "1.4.0-10", "1.4.0", "1.4.1-rc.1"],
  heron: ["2.0.dev0", "2.0a1", "2.0b1", "2.0rc1", "2.0rc2", "2.0", "2.0.post3", "2.0.1", "1!0.3"],
  crane: ["0.9~rc1-1", "0.9", "0.9-1", "0.9a", "0.9.1", "0.9+dfsg", "1.2", "1.2-3", "1.10", "1:0.1"],
};
for (const [ecosystem, list] of Object.entries(ascending)) {
  list.forEach((a, i) => list.forEach((b, j) => {
    assert.equal(compareVersions(ecosystem, a, b), Math.sign(i - j), `${ecosystem}: ${a} vs ${b}`);
  }));
}
for (const [ecosystem, a, b] of [["wren", "1.4.0+exp.7", "1.4.0"], ["heron", "2.0", "0!2.0.0"], ["crane", "1.0", "0:1.00-0"]]) {
  assert.equal(compareVersions(ecosystem, a, b), 0, `${ecosystem}: ${a} equals ${b}`);
}

const upgrade = (ecosystem, deployment_id, version) => ({ ecosystem, deployment_id, package: "libz", version });
assert.equal(slotsUsed([upgrade("heron", "d1", "2.0"), upgrade("heron", "d2", "2.0.0"), upgrade("heron", "d3", "2.0"),
  upgrade("heron", "d4", "2.1"), upgrade("crane", "d5", "2.0")]), 3);
assert.equal(slotsUsed([upgrade("plain", "d1", "2.0.0"), upgrade("plain", "d2", "2.0.0")]), 2);
console.log("version order and slot counting: ok");
