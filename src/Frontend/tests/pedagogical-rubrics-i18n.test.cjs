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
    assert.match(apiSource, /_retry/, "401 refresh must guard against retry loops");
    assert.match(
        apiSource,
        /ENDPOINT_AUTH_TOKEN/,
        "401 refresh must not retry login credential failures"
    );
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

test("pedagogical rubrics admin CRUD routes, endpoints, and i18n keys exist across all 3 locales", () => {
    const endpointsSource = fs.readFileSync(
        path.join(frontendRoot, "src", "constants", "endpoints.ts"),
        "utf8"
    );
    assert.match(endpointsSource, /ENDPOINT_PEDAGOGICAL_RUBRICS\s*=\s*['"]pedagogical-rubrics['"]/);
    assert.match(
        endpointsSource,
        /ENDPOINT_PEDAGOGICAL_RUBRICS_SETTINGS\s*=\s*['"]pedagogical-rubrics\/settings['"]/
    );

    const pagePath = path.join(
        frontendRoot,
        "src",
        "app",
        "[locale]",
        "(signed)",
        "admin",
        "pedagogical-rubrics",
        "page.tsx"
    );
    assert.ok(fs.existsSync(pagePath), "Admin pedagogical rubrics page.tsx must exist");

    const commonKeys = [
        "sidebar.options.pedagogical_rubrics",
        "pedagogical_rubrics.title",
        "pedagogical_rubrics.subtitle",
        "pedagogical_rubrics.global_language_title",
        "pedagogical_rubrics.global_language_description",
        "pedagogical_rubrics.global_language_label",
        "pedagogical_rubrics.save_language",
        "pedagogical_rubrics.view_language_label",
        "pedagogical_rubrics.active_badge",
        "pedagogical_rubrics.status_default",
        "pedagogical_rubrics.status_customized",
        "pedagogical_rubrics.col_grade",
        "pedagogical_rubrics.col_framework",
        "pedagogical_rubrics.col_word_range",
        "pedagogical_rubrics.col_status",
        "pedagogical_rubrics.col_actions",
        "pedagogical_rubrics.edit_button",
        "pedagogical_rubrics.reset_button",
        "pedagogical_rubrics.sheet_title",
        "pedagogical_rubrics.sheet_subtitle",
        "pedagogical_rubrics.field_framework_reference",
        "pedagogical_rubrics.field_age_range",
        "pedagogical_rubrics.field_reading_stage",
        "pedagogical_rubrics.field_simple_words",
        "pedagogical_rubrics.field_complex_words",
        "pedagogical_rubrics.field_narrative_text",
        "pedagogical_rubrics.field_questions",
        "pedagogical_rubrics.field_evaluation_and_feedback",
        "pedagogical_rubrics.field_min_words",
        "pedagogical_rubrics.field_max_words",
        "pedagogical_rubrics.save_rubric",
        "pedagogical_rubrics.cancel",
        "pedagogical_rubrics.access_denied",
        "pedagogical_rubrics.error_loading",
    ];

    const toastKeys = [
        "toast.success.form.rubric_updated",
        "toast.success.form.rubric_reset",
        "toast.success.form.platform_language_updated",
        "toast.errors.form.rubric_update_failed",
        "toast.errors.form.rubric_reset_failed",
        "toast.errors.form.platform_language_update_failed",
        "toast.errors.form.rubric_min_words_range",
        "toast.errors.form.rubric_max_words_range",
        "toast.errors.form.rubric_min_gt_max",
        "toast.errors.form.rubric_text_too_long",
    ];

    for (const locale of LOCALES) {
        const commonBundle = require(path.join(i18nRoot, locale, "common.json"));
        const toastBundle = require(path.join(i18nRoot, locale, "toast.json"));

        for (const key of commonKeys) {
            const val = readNested(commonBundle, key);
            assert.equal(typeof val, "string", `${locale}/common.json missing ${key}`);
            assert.ok(val.trim().length > 0, `${locale}/common.json empty ${key}`);
        }
        for (const key of toastKeys) {
            const val = readNested(toastBundle, key);
            assert.equal(typeof val, "string", `${locale}/toast.json missing ${key}`);
            assert.ok(val.trim().length > 0, `${locale}/toast.json empty ${key}`);
            assert.doesNotMatch(
                val,
                /\{[^}]+\}/,
                `${locale}/toast.json key ${key} must be parameterless for FormMessage`
            );
        }
    }
});

test("frontend pedagogical rubric interface and Zod schema match Backend canonical fields", () => {
    const ifaceSource = fs.readFileSync(
        path.join(frontendRoot, "src", "interfaces", "pedagogical-rubric.ts"),
        "utf8"
    );
    const schemaSource = fs.readFileSync(
        path.join(frontendRoot, "src", "forms", "pedagogical-rubric", "schema.ts"),
        "utf8"
    );
    const canonicalFields = [
        "curriculum_reference",
        "age_range",
        "reading_stage",
        "words_guidelines",
        "complex_words_guidelines",
        "text_guidelines",
        "target_text_word_count_min",
        "target_text_word_count_max",
        "question_guidelines",
        "evaluation_and_feedback_guidelines",
    ];
    for (const field of canonicalFields) {
        assert.ok(
            ifaceSource.includes(field),
            `interfaces/pedagogical-rubric.ts missing canonical Backend field ${field}`
        );
        assert.ok(
            schemaSource.includes(field),
            `forms/pedagogical-rubric/schema.ts missing canonical Backend field ${field}`
        );
    }
});

test("available exam grades endpoint, service, forms, group invalidations, and 3-locale i18n", () => {
    const endpointsSource = fs.readFileSync(
        path.join(frontendRoot, "src", "constants", "endpoints.ts"),
        "utf8"
    );
    assert.match(
        endpointsSource,
        /ENDPOINT_EXAMS_AVAILABLE_GRADES\s*=\s*['"]exams\/available-grades['"]/
    );

    const examServiceSource = fs.readFileSync(
        path.join(frontendRoot, "src", "services", "exam.ts"),
        "utf8"
    );
    assert.match(examServiceSource, /export async function getAvailableExamGrades\b/);
    assert.match(examServiceSource, /export function isGradeWithoutGroupsError\b/);
    assert.match(examServiceSource, /CANONICAL_GRADES\.has\(/);
    assert.match(examServiceSource, /if \(!response\?\.data\)/);
    assert.match(examServiceSource, /encodeURIComponent\(id\)/);
    assert.match(examServiceSource, /Array\.isArray\(/);
    assert.match(examServiceSource, /grade_without_groups/);
    assert.doesNotMatch(
        examServiceSource.slice(
            examServiceSource.indexOf("export async function createExam"),
            examServiceSource.indexOf("export async function deleteExamById")
        ),
        /reject\(null\)/,
        "createExam and updateExamById must propagate errors instead of reject(null)"
    );

    const createExamSource = fs.readFileSync(
        path.join(frontendRoot, "src", "forms", "exam", "FormCreateExam.tsx"),
        "utf8"
    );
    assert.doesNotMatch(createExamSource, /ENUM_GRADE_OPTIONS/);
    assert.match(createExamSource, /['"]exam-available-grades['"]/);
    assert.match(createExamSource, /getAvailableExamGrades/);
    assert.match(createExamSource, /isGradeWithoutGroupsError/);
    assert.match(createExamSource, /refetchOnWindowFocus:\s*false/);
    assert.match(createExamSource, /grade_without_groups/);
    assert.match(createExamSource, /setValue\(\s*['"]grade['"]/);

    const editExamSource = fs.readFileSync(
        path.join(frontendRoot, "src", "forms", "exam", "FormEditExam.tsx"),
        "utf8"
    );
    assert.doesNotMatch(editExamSource, /ENUM_GRADE_OPTIONS/);
    assert.match(editExamSource, /['"]exam-available-grades['"]/);
    assert.match(editExamSource, /getAvailableExamGrades/);
    assert.match(editExamSource, /isGradeWithoutGroupsError/);
    assert.match(editExamSource, /refetchOnWindowFocus:\s*false/);
    assert.match(editExamSource, /enabled:\s*!preview\s*&&\s*isEditable/);
    assert.match(editExamSource, /grade_without_groups/);
    assert.match(editExamSource, /setValue\(\s*['"]grade['"]/);

    for (const groupForm of [
        "FormCreateGroup.tsx",
        "FormEditGroup.tsx",
        "FormDeleteGroup.tsx",
        "FormImportGroup.tsx",
    ]) {
        const src = fs.readFileSync(
            path.join(frontendRoot, "src", "forms", "group", groupForm),
            "utf8"
        );
        assert.match(
            src,
            /['"]exam-available-grades['"]/,
            `${groupForm} must invalidate ['exam-available-grades']`
        );
    }

    const formKeys = [
        "form.exam.grades_loading",
        "form.exam.no_available_grades",
        "form.exam.grades_load_error",
        "form.exam.retry_load_grades",
        "form.exam.legacy_grade_no_classes_warning",
    ];
    const toastKeys = ["toast.errors.form.grade_without_groups"];

    for (const locale of LOCALES) {
        const formBundle = require(path.join(i18nRoot, locale, "form.json"));
        const toastBundle = require(path.join(i18nRoot, locale, "toast.json"));

        for (const key of formKeys) {
            const val = readNested(formBundle, key);
            assert.equal(typeof val, "string", `${locale}/form.json missing ${key}`);
            assert.ok(val.trim().length > 0, `${locale}/form.json empty ${key}`);
        }
        for (const key of toastKeys) {
            const val = readNested(toastBundle, key);
            assert.equal(typeof val, "string", `${locale}/toast.json missing ${key}`);
            assert.ok(val.trim().length > 0, `${locale}/toast.json empty ${key}`);
            assert.doesNotMatch(
                val,
                /\{[^}]+\}/,
                `${locale}/toast.json key ${key} must be parameterless for FormMessage`
            );
        }
    }
});

test("reference materials endpoints, services, admin page, RBAC guard, and 3-locale i18n", () => {
    const endpointsSource = fs.readFileSync(
        path.join(frontendRoot, "src", "constants", "endpoints.ts"),
        "utf8"
    );
    assert.match(
        endpointsSource,
        /ENDPOINT_REFERENCE_MATERIALS\s*=\s*['"]admin\/reference-materials['"]/
    );

    const i18nConfigSource = fs.readFileSync(
        path.join(frontendRoot, "src", "libs", "i18n", "i18n-config.ts"),
        "utf8"
    );
    assert.match(
        i18nConfigSource,
        /reference-materials\.json/,
        "i18n-config.ts must register reference-materials.json"
    );

    const refServicePath = path.join(
        frontendRoot,
        "src",
        "services",
        "reference-materials.ts"
    );
    assert.ok(fs.existsSync(refServicePath), "services/reference-materials.ts must exist");
    const refServiceSource = fs.readFileSync(refServicePath, "utf8");
    assert.match(refServiceSource, /axios\.put\(/);
    assert.match(refServiceSource, /content_type/);
    assert.match(refServiceSource, /if \(!response\)/);
    assert.match(refServiceSource, /if \(!response\?\.data\)/);
    assert.match(refServiceSource, /export function isReferenceMaterialError\b/);
    assert.match(refServiceSource, /export function isSafeSignedUrl\b/);
    assert.match(refServiceSource, /audio\/mp3/);
    assert.match(refServiceSource, /audio\/x-wav/);
    assert.match(refServiceSource, /audio\/x-m4a/);
    assert.match(refServiceSource, /text\/x-markdown/);
    assert.match(refServiceSource, /application\/octet-stream/);

    const examServiceSource = fs.readFileSync(
        path.join(frontendRoot, "src", "services", "exam.ts"),
        "utf8"
    );
    assert.match(examServiceSource, /isReferenceMaterialError/);

    const questionsServiceSource = fs.readFileSync(
        path.join(frontendRoot, "src", "services", "questions.ts"),
        "utf8"
    );
    assert.match(questionsServiceSource, /reference_material_id/);
    assert.match(questionsServiceSource, /if \(!response\?\.data\)/);
    assert.doesNotMatch(
        questionsServiceSource.slice(
            questionsServiceSource.indexOf("export async function getQuestions")
        ),
        /reject\(null\)/,
        "getQuestions must propagate errors instead of reject(null)"
    );

    const pagePath = path.join(
        frontendRoot,
        "src",
        "app",
        "[locale]",
        "(signed)",
        "admin",
        "reference-materials",
        "page.tsx"
    );
    assert.ok(fs.existsSync(pagePath), "Admin reference-materials page.tsx must exist");

    const componentPath = path.join(
        frontendRoot,
        "src",
        "components",
        "reference-materials",
        "ReferenceMaterials.tsx"
    );
    assert.ok(
        fs.existsSync(componentPath),
        "components/reference-materials/ReferenceMaterials.tsx must exist"
    );
    const componentSource = fs.readFileSync(componentPath, "utf8");
    assert.match(componentSource, /useRBAC\(/);
    assert.match(componentSource, /enabled:\s*isAdmin/);
    assert.match(componentSource, /access_denied/);
    assert.match(componentSource, /text-slate-800\s+dark:text-slate-100/);
    assert.match(componentSource, /sm:max-w-2xl/);

    const menuSource = fs.readFileSync(
        path.join(frontendRoot, "src", "components", "menu", "Menu.tsx"),
        "utf8"
    );
    assert.match(menuSource, /\/admin\/reference-materials/);
    assert.match(menuSource, /reference_materials/);

    const refMaterialKeys = [
        "reference_materials.title",
        "reference_materials.subtitle",
        "reference_materials.access_denied",
        "reference_materials.search_placeholder",
        "reference_materials.filter_status_all",
        "reference_materials.include_archived",
        "reference_materials.add_text_button",
        "reference_materials.upload_file_button",
        "reference_materials.status_ready",
        "reference_materials.status_processing",
        "reference_materials.status_registering",
        "reference_materials.status_failed",
        "reference_materials.badge_archived",
        "reference_materials.badge_locked",
        "reference_materials.locked_banner",
        "reference_materials.view_original",
        "reference_materials.edit_button",
        "reference_materials.retry_button",
        "reference_materials.archive_button",
        "reference_materials.restore_button",
        "reference_materials.delete_button",
        "reference_materials.delete_in_use_tooltip",
        "reference_materials.empty_state",
        "reference_materials.error_loading",
    ];
    const formKeys = [
        "form.exam.reference_material",
        "form.exam.select_reference_material",
        "form.exam.reference_materials_loading",
        "form.exam.no_reference_materials",
        "form.exam.reference_materials_load_error",
        "form.exam.retry_load_reference_materials",
        "form.exam.add_new_reference_material",
        "form.exam.replace_file",
        "form.exam.processing_reference_material",
        "form.exam.reference_material_failed",
        "form.exam.legacy_theme_readonly_notice",
        "form.exam.archived_material_readonly_notice",
        "form.exam.preview_extracted_text",
    ];
    const textEditorKeys = [
        "text-editor.button.select_reference_material_first",
        "text-editor.input.specific_knowledge_optional_focus",
    ];
    const toastKeys = [
        "toast.errors.form.reference_material_required",
        "toast.errors.form.reference_material_not_ready",
        "toast.errors.form.reference_material_archived",
        "toast.errors.form.reference_material_in_use",
        "toast.errors.form.reference_material_locked",
        "toast.errors.form.reference_material_not_found",
        "toast.errors.form.reference_material_invalid_for_question_type",
        "toast.errors.form.reference_material_upload_failed",
        "toast.errors.form.reference_material_unsupported_format",
        "toast.errors.form.reference_material_too_large",
        "toast.errors.form.reference_material_extraction_error",
        "toast.success.form.reference_material_created",
        "toast.success.form.reference_material_updated",
        "toast.success.form.reference_material_archived",
        "toast.success.form.reference_material_restored",
        "toast.success.form.reference_material_deleted",
        "toast.success.form.reference_material_retried",
    ];

    for (const locale of LOCALES) {
        const commonBundle = require(path.join(i18nRoot, locale, "common.json"));
        const refBundle = require(path.join(i18nRoot, locale, "reference-materials.json"));
        const formBundle = require(path.join(i18nRoot, locale, "form.json"));
        const editorBundle = require(path.join(i18nRoot, locale, "text-editor.json"));
        const toastBundle = require(path.join(i18nRoot, locale, "toast.json"));

        assert.equal(
            typeof readNested(commonBundle, "sidebar.options.reference_materials"),
            "string",
            `${locale}/common.json missing sidebar.options.reference_materials`
        );
        for (const key of refMaterialKeys) {
            const val = readNested(refBundle, key);
            assert.equal(
                typeof val,
                "string",
                `${locale}/reference-materials.json missing ${key}`
            );
            assert.ok(val.trim().length > 0, `${locale}/reference-materials.json empty ${key}`);
        }
        for (const key of formKeys) {
            const val = readNested(formBundle, key);
            assert.equal(typeof val, "string", `${locale}/form.json missing ${key}`);
            assert.ok(val.trim().length > 0, `${locale}/form.json empty ${key}`);
        }
        for (const key of textEditorKeys) {
            const val = readNested(editorBundle, key);
            assert.equal(typeof val, "string", `${locale}/text-editor.json missing ${key}`);
            assert.ok(val.trim().length > 0, `${locale}/text-editor.json empty ${key}`);
        }
        for (const key of toastKeys) {
            const val = readNested(toastBundle, key);
            assert.equal(typeof val, "string", `${locale}/toast.json missing ${key}`);
            assert.ok(val.trim().length > 0, `${locale}/toast.json empty ${key}`);
            assert.doesNotMatch(
                val,
                /\{[^}]+\}/,
                `${locale}/toast.json key ${key} must be parameterless for FormMessage`
            );
        }
    }
});

test("specific knowledge exam authoring uses dynamic picker, non-form inline upload, resilient polling, and ready gating", () => {
    const formQuestionsSource = fs.readFileSync(
        path.join(frontendRoot, "src", "forms", "exam", "FormQuestions.tsx"),
        "utf8"
    );
    assert.doesNotMatch(
        formQuestionsSource,
        /QuestionTheme\.MonicaAguaBoa/,
        "FormQuestions.tsx must not default new questions to QuestionTheme.MonicaAguaBoa"
    );
    assert.match(formQuestionsSource, /reference_material_id/);

    const questionDialogSource = fs.readFileSync(
        path.join(
            frontendRoot,
            "src",
            "forms",
            "exam",
            "question-dialog",
            "QuestionDialog.tsx"
        ),
        "utf8"
    );
    assert.match(questionDialogSource, /isEditable=\{isEditable\}/);
    assert.match(questionDialogSource, /['"]reference-material['"]/);
    assert.match(questionDialogSource, /refetchInterval/);
    assert.match(questionDialogSource, /errorUpdateCount\s*>=\s*5/);

    const questionsEditorSource = fs.readFileSync(
        path.join(frontendRoot, "src", "components", "visors", "QuestionsEditor.tsx"),
        "utf8"
    );
    assert.doesNotMatch(
        questionsEditorSource,
        /QuestionTheme\.MonicaAguaBoa/,
        "QuestionsEditor.tsx must not fallback to QuestionTheme.MonicaAguaBoa"
    );
    assert.doesNotMatch(
        questionsEditorSource,
        /Object\.values\(QuestionTheme\)/,
        "QuestionsEditor.tsx must not render hardcoded Object.values(QuestionTheme)"
    );
    assert.doesNotMatch(
        questionsEditorSource,
        /<SelectItem[^>]*value=['"]['"]/,
        "QuestionsEditor.tsx must never render <SelectItem value=\"\">"
    );
    assert.doesNotMatch(
        questionsEditorSource,
        /<form[\s>]/i,
        "QuestionsEditor.tsx must not render a nested <form> inside the exam form dialog"
    );
    assert.doesNotMatch(
        questionsEditorSource,
        /<Dialog[\s>]/,
        "QuestionsEditor.tsx must not stack a nested modal <Dialog>"
    );
    assert.match(questionsEditorSource, /['"]reference-materials-picker['"]/);
    assert.match(questionsEditorSource, /page_size:\s*-1/);
    assert.match(
        questionsEditorSource,
        /enabled:\s*isSpecificKnowledge\s*&&\s*!preview\s*&&\s*isEditable\s*&&\s*isAdmin/
    );
    assert.match(questionsEditorSource, /isReferenceMaterialReady/);

    const textEditorSource = fs.readFileSync(
        path.join(frontendRoot, "src", "components", "text-editor", "TextEditor.tsx"),
        "utf8"
    );
    assert.match(textEditorSource, /referenceMaterialId/);
    assert.match(textEditorSource, /isReferenceMaterialReady/);
    assert.match(textEditorSource, /select_reference_material_first/);

    const questionsContextSource = fs.readFileSync(
        path.join(frontendRoot, "src", "context", "questions.tsx"),
        "utf8"
    );
    assert.match(questionsContextSource, /handleChangeQuestionReferenceMaterial/);
    assert.match(questionsContextSource, /referenceMaterialId/);

    const schemaSource = fs.readFileSync(
        path.join(frontendRoot, "src", "forms", "exam", "schema.ts"),
        "utf8"
    );
    assert.match(schemaSource, /reference_material_id/);
    assert.match(schemaSource, /reference_material_required/);
    assert.match(schemaSource, /path:\s*\[\s*["']questions["']\s*\]/);

    for (const formFile of ["FormCreateExam.tsx", "FormEditExam.tsx"]) {
        const src = fs.readFileSync(
            path.join(frontendRoot, "src", "forms", "exam", formFile),
            "utf8"
        );
        assert.match(src, /isReferenceMaterialError/);
        assert.match(src, /getReferenceMaterialErrorToastKey/);
        assert.match(src, /['"]reference-materials-picker['"]/);
    }
});


test("frontend reference-materials service and interfaces match Backend Pydantic canonical field names", () => {
    const backendSchemasSource = fs.readFileSync(
        path.resolve(
            frontendRoot,
            "..",
            "Backend",
            "src",
            "api",
            "routers",
            "reference_materials",
            "schemas.py"
        ),
        "utf8"
    );
    const refServiceSource = fs.readFileSync(
        path.join(frontendRoot, "src", "services", "reference-materials.ts"),
        "utf8"
    );
    const refIfaceSource = fs.readFileSync(
        path.join(frontendRoot, "src", "interfaces", "reference-material.ts"),
        "utf8"
    );

    const registerUploadFields = [
        "title",
        "description",
        "filename",
        "content_type",
        "size_bytes",
    ];
    for (const field of registerUploadFields) {
        assert.ok(
            backendSchemasSource.includes(`${field}:`),
            `Backend schemas.py missing canonical field ${field}`
        );
        assert.ok(
            refServiceSource.includes(field),
            `services/reference-materials.ts missing canonical Backend field ${field}`
        );
    }

    assert.doesNotMatch(
        refServiceSource,
        /\bfile_size\b/,
        "services/reference-materials.ts must send size_bytes (not file_size) to match Backend ReferenceMaterialRegisterUpload"
    );
    assert.ok(
        refIfaceSource.includes("size_bytes"),
        "interfaces/reference-material.ts must declare size_bytes matching Backend ReferenceMaterialListItem"
    );
    assert.doesNotMatch(
        refIfaceSource,
        /\bfile_size\b/,
        "interfaces/reference-material.ts must not use stale field name file_size"
    );
});


test("every QuestionType including specific_knowledge has 3-locale i18n keys in preview, form, and text-editor", () => {
    const allQuestionTypes = [
        "words",
        "complex_words",
        "phrases",
        "multiple_choice",
        "logical_situations",
        "understanding_check",
        "short_explanations",
        "specific_knowledge",
    ];
    const openQuestionTypes = [
        "logical_situations",
        "understanding_check",
        "short_explanations",
        "specific_knowledge",
    ];

    for (const locale of LOCALES) {
        const previewBundle = require(path.join(i18nRoot, locale, "preview.json"));
        const formBundle = require(path.join(i18nRoot, locale, "form.json"));
        const editorBundle = require(path.join(i18nRoot, locale, "text-editor.json"));

        for (const qType of allQuestionTypes) {
            const previewVal = readNested(previewBundle, `preview.questions.${qType}`);
            assert.equal(
                typeof previewVal,
                "string",
                `${locale}/preview.json missing preview.questions.${qType}`
            );
            assert.ok(previewVal.trim().length > 0);

            const formVal = readNested(formBundle, `form.exam.${qType}`);
            assert.equal(
                typeof formVal,
                "string",
                `${locale}/form.json missing form.exam.${qType}`
            );
            assert.ok(formVal.trim().length > 0);

            const editorVal = readNested(editorBundle, `text-editor.editor.${qType}`);
            assert.equal(
                typeof editorVal,
                "string",
                `${locale}/text-editor.json missing text-editor.editor.${qType}`
            );
            assert.ok(editorVal.trim().length > 0);

            const inputVal = readNested(editorBundle, `text-editor.input.${qType}`);
            assert.equal(
                typeof inputVal,
                "string",
                `${locale}/text-editor.json missing text-editor.input.${qType}`
            );
            assert.ok(inputVal.trim().length > 0);
        }

        for (const section of ["create", "edit", "preview"]) {
            for (const qType of openQuestionTypes) {
                const nestedVal = readNested(
                    formBundle,
                    `form.exam.${section}.${qType}`
                );
                assert.equal(
                    typeof nestedVal,
                    "string",
                    `${locale}/form.json missing form.exam.${section}.${qType}`
                );
                assert.ok(nestedVal.trim().length > 0);
            }
        }
    }
});


test("sidebar width and menu label layout prevent horizontal overflow for all 3-locale menu options", () => {
    const sidebarCss = fs.readFileSync(
        path.join(frontendRoot, "src", "styles", "sidebar.css"),
        "utf8"
    );
    const widthMatch = sidebarCss.match(/\.sidebar-open\s*\{[^}]*width:\s*(\d+)px/s);
    assert.ok(widthMatch, "sidebar.css must define pixel width for .sidebar-open");
    const openWidthPx = Number(widthMatch[1]);
    assert.ok(
        openWidthPx >= 300,
        `Expected .sidebar-open width >= 300px to fit localized menu labels, got ${openWidthPx}px`
    );

    const sidebarSource = fs.readFileSync(
        path.join(frontendRoot, "src", "components", "sidebar", "Sidebar.tsx"),
        "utf8"
    );
    assert.match(
        sidebarSource,
        /overflow-x-hidden/,
        "Sidebar.tsx desktop <aside> must set overflow-x-hidden to prevent horizontal overflow"
    );

    const menuSource = fs.readFileSync(
        path.join(frontendRoot, "src", "components", "menu", "Menu.tsx"),
        "utf8"
    );
    assert.match(
        menuSource,
        /shrink-0/,
        "Menu.tsx icon wrapper must use shrink-0 so icons are never compressed"
    );
    assert.match(
        menuSource,
        /truncate/,
        "Menu.tsx option labels must use truncate as a horizontal overflow safeguard"
    );
});
