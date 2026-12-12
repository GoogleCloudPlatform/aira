"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const frontendRoot = path.resolve(__dirname, "..");
const i18nRoot = path.join(frontendRoot, "src", "libs", "i18n", "languages");
const LOCALES = ["en-US", "pt-BR", "es-ES"];

function readNested(obj, dottedPath) {
    return dottedPath.split(".").reduce((acc, part) => {
        if (acc && Object.prototype.hasOwnProperty.call(acc, part)) {
            return acc[part];
        }
        return undefined;
    }, obj);
}

test("enums.ts defines canonical THIRD_ELEMENTARY_SCHOOL = '3º Ano' and 12 grades", () => {
    const enumsSource = fs.readFileSync(
        path.join(frontendRoot, "src", "constants", "enums.ts"),
        "utf8"
    );
    assert.match(
        enumsSource,
        /export const THIRD_ELEMENTARY_SCHOOL\s*=\s*['"]3º Ano['"]/,
        "THIRD_ELEMENTARY_SCHOOL must match Backend Grades.THIRD_FUND ('3º Ano')"
    );
    assert.doesNotMatch(
        enumsSource,
        /3ª Ano/,
        "Typo '3ª Ano' must not appear in enums.ts"
    );

    const expectedGrades = [
        "1º Ano",
        "2º Ano",
        "3º Ano",
        "4º Ano",
        "5º Ano",
        "6º Ano",
        "7º Ano",
        "8º Ano",
        "9º Ano",
        "1ª Série",
        "2ª Série",
        "3ª Série",
    ];
    for (const grade of expectedGrades) {
        assert.ok(
            enumsSource.includes(`'${grade}'`) || enumsSource.includes(`"${grade}"`),
            `Missing canonical grade ${grade} in enums.ts`
        );
    }
});

test("api.ts 401 refresh retries PUT, forwards params, and returns retried response", () => {
    const apiSource = fs.readFileSync(
        path.join(frontendRoot, "src", "api", "api.ts"),
        "utf8"
    );
    assert.match(apiSource, /case\s+["']PUT["']\s*:/, "remakeRequest must handle PUT");
    assert.match(apiSource, /params/, "remakeRequest must forward config.params");
    assert.match(
        apiSource,
        /return\s+retryResponse\b|return\s+data\b/,
        "401 refresh must return the retried AxiosResponse"
    );
});

test("grade-first exam authoring i18n keys exist across all 3 locales", () => {
    const formKeys = [
        "form.exam.select_grade_first",
        "form.exam.grade_changed_warning",
        "form.exam.create.grade_placeholder",
        "form.exam.edit.grade_placeholder",
    ];
    const toastKeys = [
        "toast.warnings.form.exam_grade_changed",
        "toast.errors.form.generate_question",
        "toast.errors.form.select_grade_first",
    ];
    const textEditorKeys = [
        "text-editor.button.select_grade_first",
    ];

    for (const locale of LOCALES) {
        const formBundle = require(path.join(i18nRoot, locale, "form.json"));
        const toastBundle = require(path.join(i18nRoot, locale, "toast.json"));
        const editorBundle = require(path.join(i18nRoot, locale, "text-editor.json"));

        for (const key of formKeys) {
            const val = readNested(formBundle, key);
            assert.equal(typeof val, "string", `${locale}/form.json missing ${key}`);
            assert.ok(val.trim().length > 0, `${locale}/form.json empty ${key}`);
        }
        for (const key of toastKeys) {
            const val = readNested(toastBundle, key);
            assert.equal(typeof val, "string", `${locale}/toast.json missing ${key}`);
            assert.ok(val.trim().length > 0, `${locale}/toast.json empty ${key}`);
        }
        for (const key of textEditorKeys) {
            const val = readNested(editorBundle, key);
            assert.equal(typeof val, "string", `${locale}/text-editor.json missing ${key}`);
            assert.ok(val.trim().length > 0, `${locale}/text-editor.json empty ${key}`);
        }
    }
});
