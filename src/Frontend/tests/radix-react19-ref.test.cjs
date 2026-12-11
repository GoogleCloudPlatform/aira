"use strict";

process.env.NODE_ENV = "development";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const Module = require("node:module");
const path = require("node:path");
const test = require("node:test");

const frontendRoot = path.resolve(__dirname, "..");
const nextReact = require.resolve("next/dist/compiled/react", { paths: [frontendRoot] });
const nextReactJsx = require.resolve("next/dist/compiled/react/jsx-runtime", { paths: [frontendRoot] });
const nextReactDom = require.resolve("next/dist/compiled/react-dom", { paths: [frontendRoot] });
const nextReactDomServer = require.resolve("next/dist/compiled/react-dom/server.node", { paths: [frontendRoot] });

const originalResolveFilename = Module._resolveFilename;
Module._resolveFilename = function (request, parent, isMain, options) {
    if (request === "react") return nextReact;
    if (request === "react/jsx-runtime") return nextReactJsx;
    if (request === "react-dom") return nextReactDom;
    return originalResolveFilename.call(this, request, parent, isMain, options);
};

const React = require("react");
const { renderToStaticMarkup } = require(nextReactDomServer);

const REACT_19_REF_ERROR = "Accessing element.ref was removed in React 19";
let targetCounter = 0;

// Use a distinct component displayName per assertion so React 19 dev warning deduplication cannot hide failures.
function makeRefTarget(tag) {
    const Target = React.forwardRef((props, ref) => React.createElement(tag, { ...props, ref }));
    Target.displayName = `RefTarget_${tag}_${++targetCounter}`;
    return Target;
}

function captureRefErrors(fn) {
    const errors = [];
    const originalError = console.error;
    console.error = (...args) => {
        const message = args.map(String).join(" ");
        if (message.includes(REACT_19_REF_ERROR)) {
            errors.push(message);
        }
    };
    try {
        fn();
    } finally {
        console.error = originalError;
    }
    return errors;
}

function listNodeModulesPackages(nodeModulesDir) {
    if (!fs.existsSync(nodeModulesDir)) return [];
    const results = [];
    for (const entry of fs.readdirSync(nodeModulesDir, { withFileTypes: true })) {
        if (entry.name.startsWith(".")) continue;
        const fullPath = path.join(nodeModulesDir, entry.name);
        if (entry.name.startsWith("@")) {
            for (const scoped of fs.readdirSync(fullPath, { withFileTypes: true })) {
                results.push({
                    name: `${entry.name}/${scoped.name}`,
                    pkgPath: path.join(fullPath, scoped.name),
                });
            }
        } else {
            results.push({ name: entry.name, pkgPath: fullPath });
        }
    }
    return results;
}

function collectReachableRadixEntries(targetPkg) {
    const pkgJson = JSON.parse(fs.readFileSync(path.join(frontendRoot, "package.json"), "utf8"));
    const queue = Object.keys(pkgJson.dependencies || {}).map((name) =>
        path.join(frontendRoot, "node_modules", name)
    );
    const visitedRealDirs = new Set();
    const entries = new Set();

    while (queue.length > 0) {
        const candidate = queue.pop();
        if (!fs.existsSync(candidate)) continue;
        const realDir = fs.realpathSync(candidate);
        if (visitedRealDirs.has(realDir)) continue;
        visitedRealDirs.add(realDir);

        const parentNodeModules = path.basename(path.dirname(realDir)).startsWith("@")
            ? path.dirname(path.dirname(realDir))
            : path.dirname(realDir);

        for (const nmDir of [parentNodeModules, path.join(realDir, "node_modules")]) {
            for (const dep of listNodeModulesPackages(nmDir)) {
                if (dep.name === targetPkg) {
                    entries.add(require.resolve(fs.realpathSync(dep.pkgPath)));
                }
                queue.push(dep.pkgPath);
            }
        }
    }

    return [...entries].sort();
}

test("Next.js App Router runtime is React 19 development build", () => {
    assert.match(React.version, /^19\./);
});

test("direct @radix-ui/react-slot does not read element.ref (FormControl path)", () => {
    const { Slot } = require(require.resolve("@radix-ui/react-slot", { paths: [frontendRoot] }));
    const InputTarget = makeRefTarget("input");
    const errors = captureRefErrors(() => {
        renderToStaticMarkup(React.createElement(Slot, { ref: () => {} }, React.createElement(InputTarget, { ref: () => {} })));
    });
    assert.deepEqual(errors, []);
});

test("PopoverTrigger asChild does not read element.ref (Language switcher path)", () => {
    const Popover = require(require.resolve("@radix-ui/react-popover", { paths: [frontendRoot] }));
    const ButtonTarget = makeRefTarget("button");
    const errors = captureRefErrors(() => {
        renderToStaticMarkup(
            React.createElement(
                Popover.Root,
                null,
                React.createElement(
                    Popover.Trigger,
                    { asChild: true },
                    React.createElement(ButtonTarget, { ref: () => {} }, "lang")
                )
            )
        );
    });
    assert.deepEqual(errors, []);
});

test("every reachable @radix-ui/react-slot and @radix-ui/react-presence copy is React 19 ref-safe", () => {
    const slotEntries = collectReachableRadixEntries("@radix-ui/react-slot");
    assert.ok(slotEntries.length > 0, "expected at least one reachable @radix-ui/react-slot entry");
    for (const entry of slotEntries) {
        const { Slot } = require(entry);
        const InputTarget = makeRefTarget("input");
        const errors = captureRefErrors(() => {
            renderToStaticMarkup(
                React.createElement(Slot, { ref: () => {} }, React.createElement(InputTarget, { ref: () => {} }))
            );
        });
        assert.deepEqual(errors, [], `React 19 element.ref error from ${entry}`);
    }

    const presenceEntries = collectReachableRadixEntries("@radix-ui/react-presence");
    assert.ok(presenceEntries.length > 0, "expected at least one reachable @radix-ui/react-presence entry");
    for (const entry of presenceEntries) {
        const { Presence } = require(entry);
        const DivTarget = makeRefTarget("div");
        const errors = captureRefErrors(() => {
            renderToStaticMarkup(
                React.createElement(Presence, { present: true }, React.createElement(DivTarget, { ref: () => {} }))
            );
        });
        assert.deepEqual(errors, [], `React 19 element.ref error from ${entry}`);
    }
});
