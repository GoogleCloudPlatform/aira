import { api } from '@/api/api';
import { ENDPOINT_DASHBOARD_V2 } from '@/constants/endpoints';
import {
    IDashboardExamsCohorts,
    IDashboardFilters,
    IDashboardOverview,
    IDashboardSettings,
    IDashboardSettingsUpdate,
    IDashboardStudentDetail,
    IDashboardStudentsPage,
    IDashboardSyncResult,
    TDashboardSortBy,
    TDashboardSortDir,
} from '@/interfaces/dashboard';

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function isValidUuid(value?: string | null): boolean {
    return Boolean(value && UUID_RE.test(value));
}

export function buildDashboardQueryString(
    params: Record<string, string | number | string[] | undefined | null>
): string {
    const search = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
        if (value === undefined || value === null || value === '') {
            continue;
        }
        if (Array.isArray(value)) {
            for (const item of value) {
                if (item !== undefined && item !== null && item !== '') {
                    search.append(key, String(item));
                }
            }
        } else {
            search.set(key, String(value));
        }
    }
    return search.toString();
}

function withQuery(
    path: string,
    params: Record<string, string | number | string[] | undefined | null>
): string {
    const qs = buildDashboardQueryString(params);
    return qs ? `${path}?${qs}` : path;
}

export async function getDashboardOverview(
    filters: IDashboardFilters
): Promise<IDashboardOverview> {
    const url = withQuery(`${ENDPOINT_DASHBOARD_V2}/overview`, { ...filters });
    const response = await api.get<IDashboardOverview>(url);
    if (!response?.data) {
        throw new Error('Empty dashboard overview response');
    }
    return response.data;
}

export async function getDashboardStudents(
    filters: IDashboardFilters,
    options: {
        page: number;
        page_size: number;
        sort_by: TDashboardSortBy;
        sort_dir: TDashboardSortDir;
    }
): Promise<IDashboardStudentsPage> {
    const url = withQuery(`${ENDPOINT_DASHBOARD_V2}/students`, {
        ...filters,
        page: options.page,
        page_size: options.page_size,
        sort_by: options.sort_by,
        sort_dir: options.sort_dir,
    });
    const response = await api.get<IDashboardStudentsPage>(url);
    if (!response?.data) {
        throw new Error('Empty dashboard students response');
    }
    return response.data;
}

export async function getDashboardStudentDetail(
    studentId: string,
    filters?: Pick<IDashboardFilters, 'exam_id' | 'start_date' | 'end_date'>
): Promise<IDashboardStudentDetail> {
    if (!isValidUuid(studentId)) {
        throw new Error('Invalid student identifier');
    }
    const url = withQuery(
        `${ENDPOINT_DASHBOARD_V2}/students/${encodeURIComponent(studentId)}`,
        { ...(filters ?? {}) }
    );
    const response = await api.get<IDashboardStudentDetail>(url);
    if (!response?.data) {
        throw new Error('Empty student detail response');
    }
    return response.data;
}

export async function getDashboardExamsCohorts(
    filters: IDashboardFilters
): Promise<IDashboardExamsCohorts> {
    const url = withQuery(`${ENDPOINT_DASHBOARD_V2}/exams-cohorts`, { ...filters });
    const response = await api.get<IDashboardExamsCohorts>(url);
    if (!response?.data) {
        throw new Error('Empty exams and cohorts response');
    }
    return response.data;
}

export async function exportDashboardCsv(filters: IDashboardFilters): Promise<Blob> {
    const url = withQuery(`${ENDPOINT_DASHBOARD_V2}/export`, { ...filters });
    const response = await api.get<string>(url, { responseType: 'text' });
    if (!response?.data && response?.data !== '') {
        throw new Error('Empty CSV export response');
    }
    return new Blob([response.data], { type: 'text/csv;charset=utf-8;' });
}

export async function getDashboardSettings(): Promise<IDashboardSettings> {
    const response = await api.get<IDashboardSettings>(
        `${ENDPOINT_DASHBOARD_V2}/settings`
    );
    if (!response?.data) {
        throw new Error('Empty dashboard settings response');
    }
    return response.data;
}

export async function updateDashboardSettings(
    payload: IDashboardSettingsUpdate
): Promise<IDashboardSettings> {
    const response = await api.put<IDashboardSettings>(
        `${ENDPOINT_DASHBOARD_V2}/settings`,
        payload
    );
    if (!response?.data) {
        throw new Error('Empty updated dashboard settings response');
    }
    return response.data;
}

export async function resetDashboardSettings(): Promise<IDashboardSettings> {
    const response = await api.post<IDashboardSettings>(
        `${ENDPOINT_DASHBOARD_V2}/settings/reset`
    );
    if (!response?.data) {
        throw new Error('Empty reset dashboard settings response');
    }
    return response.data;
}

export async function triggerDashboardSync(): Promise<IDashboardSyncResult> {
    const response = await api.post<IDashboardSyncResult>(
        `${ENDPOINT_DASHBOARD_V2}/sync`
    );
    if (!response?.data) {
        throw new Error('Empty dashboard sync response');
    }
    return response.data;
}
