const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const FRONTEND_ROOT = path.resolve(__dirname, '..');

function readFrontend(relPath) {
    return fs.readFileSync(path.join(FRONTEND_ROOT, relPath), 'utf8');
}

function collectLeafKeys(obj, prefix = '') {
    const keys = [];
    for (const [k, v] of Object.entries(obj)) {
        const next = prefix ? `${prefix}.${k}` : k;
        if (v && typeof v === 'object' && !Array.isArray(v)) {
            keys.push(...collectLeafKeys(v, next));
        } else {
            keys.push(next);
        }
    }
    return keys.sort();
}

test('intervention_plan i18n keys have 100% 3-locale parity and parameterless toast keys', () => {
    const locales = ['en-US', 'pt-BR', 'es-ES'];
    const dashKeysByLocale = {};
    for (const locale of locales) {
        const dash = JSON.parse(
            readFrontend(`src/libs/i18n/languages/${locale}/dashboard.json`)
        );
        assert.ok(dash.dashboard.intervention_plan, `${locale} missing intervention_plan`);
        dashKeysByLocale[locale] = collectLeafKeys(dash.dashboard.intervention_plan);

        const toastJson = JSON.parse(
            readFrontend(`src/libs/i18n/languages/${locale}/toast.json`)
        );
        for (const k of [
            'intervention_plan_generated',
            'intervention_plan_copied',
        ]) {
            const val = toastJson.toast.success.form[k];
            assert.equal(typeof val, 'string', `${locale} missing toast.success.form.${k}`);
            assert.ok(!val.includes('{'), `${locale} toast.success.form.${k} must be parameterless`);
        }
        for (const k of [
            'intervention_plan_copy_failed',
            'intervention_plan_kb_download_failed',
        ]) {
            const val = toastJson.toast.errors.form[k];
            assert.equal(typeof val, 'string', `${locale} missing toast.errors.form.${k}`);
            assert.ok(!val.includes('{'), `${locale} toast.errors.form.${k} must be parameterless`);
        }
    }
    assert.deepEqual(dashKeysByLocale['pt-BR'], dashKeysByLocale['en-US']);
    assert.deepEqual(dashKeysByLocale['es-ES'], dashKeysByLocale['en-US']);
});

test('services/dashboard.ts validates UUIDs, encodes params, checks isSafeSignedUrl, and guards silent 404', () => {
    const src = readFrontend('src/services/dashboard.ts');
    assert.match(src, /getStudentInterventionPlan/);
    assert.match(src, /getStudentInterventionPlanById/);
    assert.match(src, /generateStudentInterventionPlan/);
    assert.match(src, /getEducatorKbFileViewUrl/);
    assert.match(src, /isSafeSignedUrl/);
    assert.match(src, /isSilent404Error/);
    assert.match(src, /encodeURIComponent\(studentId\)/);
    assert.match(src, /encodeURIComponent\(fileId\)/);
});

test('InterventionPlanPanel and PrintView satisfy security, clipboard fallback, mutation vars, and print isolation', () => {
    const panel = readFrontend('src/components/dashboard/InterventionPlanPanel.tsx');
    const printView = readFrontend('src/components/dashboard/InterventionPlanPrintView.tsx');
    const globalsCss = readFrontend('src/styles/globals.css');
    const sheetSrc = readFrontend('src/components/ui/sheet.tsx');
    const signedLayout = readFrontend('src/app/[locale]/(signed)/layout.tsx');

    assert.ok(!panel.includes('dangerouslySetInnerHTML'));
    assert.ok(!printView.includes('dangerouslySetInnerHTML'));
    assert.match(panel, /mutationFn:\s*\(vars:/);
    assert.match(panel, /isValidUuid\(studentId\)\s*&&\s*!hasDateError/);
    assert.match(panel, /navigator\.clipboard\?\.writeText/);
    assert.match(panel, /execCommand\('copy'\)/);
    assert.match(panel, /isSafeSignedUrl/);
    assert.match(printView, /hidden print:block/);
    assert.match(globalsCss, /body\[data-scroll-locked\]/);
    assert.match(sheetSrc, /print:hidden/);
    assert.match(signedLayout, /print:hidden/);
});

test('OverviewTab avoids nested buttons, StudentsTab uses intervention_reasons, and StudentDashboard stays untouched', () => {
    const overview = readFrontend('src/components/dashboard/OverviewTab.tsx');
    const students = readFrontend('src/components/dashboard/StudentsTab.tsx');
    const studentDash = readFrontend('src/components/dashboard/StudentDashboard.tsx');
    const drawer = readFrontend('src/components/dashboard/StudentDetailDrawer.tsx');

    assert.match(overview, /role="group"/);
    assert.match(overview, /onOpenInterventionPlan/);
    assert.match(students, /row\.intervention_reasons\.length/);
    assert.match(students, /stopPropagation/);
    assert.match(drawer, /InterventionPlanPanel/);
    assert.match(drawer, /key=\{studentId\}/);
    assert.ok(!studentDash.includes('InterventionPlan'));
});
