import axios, { AxiosProgressEvent } from "axios";
import { api } from "@/api/api";
import { ENDPOINT_REFERENCE_MATERIALS } from "@/constants/endpoints";
import {
    IReferenceMaterialDetail,
    IReferenceMaterialRegisterUploadResponse,
    IReferenceMaterialsListResponse,
    IReferenceMaterialViewResponse,
    ReferenceMaterialStatus,
} from "@/interfaces/reference-material";

const MB = 1024 * 1024;

export const ACCEPTED_REFERENCE_MATERIAL_EXTENSIONS =
    ".txt,.md,.html,.htm,.docx,.pptx,.pdf,.png,.jpg,.jpeg,.webp,.mp3,.wav,.m4a,.ogg,.flac,.mp4,.webm,.mov";

const EXTENSION_TO_CANONICAL_MIME: Record<string, string> = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".html": "text/html",
    ".htm": "text/html",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
};

const MIME_ALIAS_MAP: Record<string, string> = {
    "text/x-markdown": "text/markdown",
    "audio/mp3": "audio/mpeg",
    "audio/x-wav": "audio/wav",
    "audio/wave": "audio/wav",
    "audio/x-m4a": "audio/mp4",
    "audio/m4a": "audio/mp4",
    "audio/x-flac": "audio/flac",
    "image/jpg": "image/jpeg",
};

const MAX_BYTES_BY_MIME: Record<string, number> = {
    "text/plain": 10 * MB,
    "text/markdown": 10 * MB,
    "text/html": 10 * MB,
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": 25 * MB,
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": 25 * MB,
    "application/pdf": 50 * MB,
    "image/png": 14 * MB,
    "image/jpeg": 14 * MB,
    "image/webp": 14 * MB,
    "audio/mpeg": 50 * MB,
    "audio/wav": 50 * MB,
    "audio/mp4": 50 * MB,
    "audio/ogg": 50 * MB,
    "audio/flac": 50 * MB,
    "video/mp4": 250 * MB,
    "video/webm": 250 * MB,
    "video/quicktime": 250 * MB,
};

const REFERENCE_MATERIAL_ERROR_CODES = new Set<string>([
    "reference_material_required",
    "reference_material_not_ready",
    "reference_material_archived",
    "reference_material_in_use",
    "reference_material_locked",
    "reference_material_not_found",
    "reference_material_invalid_for_question_type",
    "reference_material_invalid_state",
    "unsupported_reference_material_format",
    "reference_material_too_large",
    "reference_material_extraction_error",
]);

const ERROR_CODE_TO_TOAST_KEY: Record<string, string> = {
    reference_material_required: "toast.errors.form.reference_material_required",
    reference_material_not_ready: "toast.errors.form.reference_material_not_ready",
    reference_material_archived: "toast.errors.form.reference_material_archived",
    reference_material_in_use: "toast.errors.form.reference_material_in_use",
    reference_material_locked: "toast.errors.form.reference_material_locked",
    reference_material_not_found: "toast.errors.form.reference_material_not_found",
    reference_material_invalid_for_question_type:
        "toast.errors.form.reference_material_invalid_for_question_type",
    reference_material_invalid_state: "toast.errors.form.reference_material_not_ready",
    unsupported_reference_material_format:
        "toast.errors.form.reference_material_unsupported_format",
    reference_material_too_large: "toast.errors.form.reference_material_too_large",
    reference_material_extraction_error:
        "toast.errors.form.reference_material_extraction_error",
};

export function getReferenceMaterialErrorCode(error: unknown): string | null {
    if (!axios.isAxiosError(error)) {
        return null;
    }
    const code = error.response?.data?.code;
    return typeof code === "string" ? code : null;
}

export function isReferenceMaterialError(error: unknown): boolean {
    const code = getReferenceMaterialErrorCode(error);
    return code !== null && REFERENCE_MATERIAL_ERROR_CODES.has(code);
}

export function getReferenceMaterialErrorToastKey(
    error: unknown,
    fallbackKey = "toast.errors.form.action_failed"
): string {
    const code = getReferenceMaterialErrorCode(error);
    if (code && ERROR_CODE_TO_TOAST_KEY[code]) {
        return ERROR_CODE_TO_TOAST_KEY[code];
    }
    return fallbackKey;
}

export function getFileExtension(filename: string): string {
    const dotIndex = filename.lastIndexOf(".");
    if (dotIndex < 0) return "";
    return filename.slice(dotIndex).toLowerCase();
}

export function normalizeReferenceMaterialMimeType(file: File): string | null {
    const ext = getFileExtension(file.name);
    const expectedFromExt = EXTENSION_TO_CANONICAL_MIME[ext];
    if (!expectedFromExt) {
        return null;
    }
    const rawMime = (file.type || "").split(";")[0].trim().toLowerCase();
    if (!rawMime || rawMime === "application/octet-stream") {
        return expectedFromExt;
    }
    const canonical = MIME_ALIAS_MAP[rawMime] ?? rawMime;
    if (canonical === expectedFromExt) {
        return canonical;
    }
    // Browsers sometimes report audio/mpeg or video/webm variants loosely; trust extension when family matches
    if (
        (expectedFromExt.startsWith("text/") && canonical.startsWith("text/")) ||
        (expectedFromExt.startsWith("audio/") && canonical.startsWith("audio/")) ||
        (expectedFromExt.startsWith("video/") && canonical.startsWith("video/"))
    ) {
        return expectedFromExt;
    }
    return null;
}

export function validateReferenceMaterialFile(
    file: File
): { ok: true; contentType: string } | { ok: false; errorKey: string } {
    const contentType = normalizeReferenceMaterialMimeType(file);
    if (!contentType) {
        return {
            ok: false,
            errorKey: "toast.errors.form.reference_material_unsupported_format",
        };
    }
    const maxBytes = MAX_BYTES_BY_MIME[contentType];
    if (file.size <= 0) {
        return {
            ok: false,
            errorKey: "toast.errors.form.reference_material_extraction_error",
        };
    }
    if (!maxBytes || file.size > maxBytes) {
        return {
            ok: false,
            errorKey: "toast.errors.form.reference_material_too_large",
        };
    }
    return { ok: true, contentType };
}

export function isSafeSignedUrl(rawUrl: string): boolean {
    try {
        const parsed = new URL(rawUrl);
        if (parsed.protocol === "https:") return true;
        return (
            parsed.protocol === "http:" &&
            (parsed.hostname === "localhost" || parsed.hostname === "127.0.0.1")
        );
    } catch {
        return false;
    }
}

export interface IListReferenceMaterialsParams {
    page?: number;
    page_size?: number;
    q?: string;
    status?: ReferenceMaterialStatus | "";
    include_archived?: boolean;
}

export async function listReferenceMaterials(
    params: IListReferenceMaterialsParams = {}
): Promise<IReferenceMaterialsListResponse> {
    const queryParams: Record<string, string | number | boolean> = {};
    if (params.page !== undefined) queryParams.page = params.page;
    if (params.page_size !== undefined) queryParams.page_size = params.page_size;
    if (params.q && params.q.trim()) queryParams.q = params.q.trim();
    if (params.status) queryParams.status = params.status;
    if (params.include_archived !== undefined) {
        queryParams.include_archived = params.include_archived;
    }
    const response = await api.get<IReferenceMaterialsListResponse>(
        ENDPOINT_REFERENCE_MATERIALS,
        { params: queryParams }
    );
    if (!response?.data) {
        throw new Error("Empty reference materials list response");
    }
    return response.data;
}

export async function getReferenceMaterialById(
    id: string
): Promise<IReferenceMaterialDetail> {
    const response = await api.get<IReferenceMaterialDetail>(
        `${ENDPOINT_REFERENCE_MATERIALS}/${encodeURIComponent(id)}`
    );
    if (!response?.data) {
        throw new Error("Reference material not found");
    }
    return response.data;
}

export async function createTextReferenceMaterial(payload: {
    title: string;
    description?: string | null;
    extracted_text: string;
}): Promise<IReferenceMaterialDetail> {
    const response = await api.post<IReferenceMaterialDetail>(
        `${ENDPOINT_REFERENCE_MATERIALS}/text`,
        payload
    );
    if (!response?.data) {
        throw new Error("Empty reference material response");
    }
    return response.data;
}

export async function registerReferenceMaterialUpload(payload: {
    title: string;
    description?: string | null;
    filename: string;
    content_type: string;
    size_bytes: number;
}): Promise<IReferenceMaterialRegisterUploadResponse> {
    const response = await api.post<IReferenceMaterialRegisterUploadResponse>(
        `${ENDPOINT_REFERENCE_MATERIALS}/register-upload`,
        payload
    );
    if (!response?.data) {
        throw new Error("Empty register-upload response");
    }
    return response.data;
}

// Direct binary upload to GCS V4 signed PUT URL using server-authoritative content_type
// Source: https://cloud.google.com/storage/docs/access-control/signing-urls-with-helpers
export async function uploadFileToSignedUrl(
    signedUrl: string,
    file: File,
    contentType: string,
    onProgress?: (percent: number) => void
): Promise<void> {
    if (!isSafeSignedUrl(signedUrl)) {
        throw new Error("Unsafe upload URL");
    }
    await axios.put(signedUrl, file, {
        headers: { "Content-Type": contentType },
        timeout: 300_000,
        onUploadProgress: (event: AxiosProgressEvent) => {
            if (onProgress && event.total && event.total > 0) {
                const percent = Math.min(
                    100,
                    Math.round((event.loaded * 100) / event.total)
                );
                onProgress(percent);
            }
        },
    });
}

export async function confirmReferenceMaterialUpload(
    id: string
): Promise<IReferenceMaterialDetail> {
    const response = await api.post<IReferenceMaterialDetail>(
        `${ENDPOINT_REFERENCE_MATERIALS}/${encodeURIComponent(id)}/confirm-upload`
    );
    if (!response?.data) {
        throw new Error("Empty confirm-upload response");
    }
    return response.data;
}

export async function uploadReferenceMaterialFile(params: {
    title: string;
    description?: string | null;
    file: File;
    contentType: string;
    onProgress?: (percent: number) => void;
}): Promise<IReferenceMaterialDetail> {
    const registered = await registerReferenceMaterialUpload({
        title: params.title,
        description: params.description ?? null,
        filename: params.file.name,
        content_type: params.contentType,
        size_bytes: params.file.size,
    });
    try {
        await uploadFileToSignedUrl(
            registered.signed_url,
            params.file,
            registered.content_type,
            params.onProgress
        );
    } catch (uploadError) {
        try {
            await deleteReferenceMaterial(registered.id);
        } catch {
            // Best-effort cleanup of orphaned registering row
        }
        throw uploadError;
    }
    return confirmReferenceMaterialUpload(registered.id);
}

export async function updateReferenceMaterial(
    id: string,
    payload: {
        title?: string;
        description?: string | null;
        extracted_text?: string;
    }
): Promise<IReferenceMaterialDetail> {
    const response = await api.patch<IReferenceMaterialDetail>(
        `${ENDPOINT_REFERENCE_MATERIALS}/${encodeURIComponent(id)}`,
        payload
    );
    if (!response?.data) {
        throw new Error("Empty update reference material response");
    }
    return response.data;
}

export async function archiveReferenceMaterial(
    id: string
): Promise<IReferenceMaterialDetail> {
    const response = await api.post<IReferenceMaterialDetail>(
        `${ENDPOINT_REFERENCE_MATERIALS}/${encodeURIComponent(id)}/archive`
    );
    if (!response?.data) {
        throw new Error("Empty archive response");
    }
    return response.data;
}

export async function restoreReferenceMaterial(
    id: string
): Promise<IReferenceMaterialDetail> {
    const response = await api.post<IReferenceMaterialDetail>(
        `${ENDPOINT_REFERENCE_MATERIALS}/${encodeURIComponent(id)}/restore`
    );
    if (!response?.data) {
        throw new Error("Empty restore response");
    }
    return response.data;
}

export async function retryReferenceMaterial(
    id: string
): Promise<IReferenceMaterialDetail> {
    const response = await api.post<IReferenceMaterialDetail>(
        `${ENDPOINT_REFERENCE_MATERIALS}/${encodeURIComponent(id)}/retry`
    );
    if (!response?.data) {
        throw new Error("Empty retry response");
    }
    return response.data;
}

export async function getReferenceMaterialViewUrl(
    id: string
): Promise<IReferenceMaterialViewResponse> {
    const response = await api.get<IReferenceMaterialViewResponse>(
        `${ENDPOINT_REFERENCE_MATERIALS}/${encodeURIComponent(id)}/view`
    );
    if (!response?.data?.url || !isSafeSignedUrl(response.data.url)) {
        throw new Error("Invalid view URL response");
    }
    return response.data;
}

// 204 No Content delete guard (response.data is "" on 204, response is undefined on api.ts 404)
export async function deleteReferenceMaterial(id: string): Promise<void> {
    const response = await api.delete(
        `${ENDPOINT_REFERENCE_MATERIALS}/${encodeURIComponent(id)}`
    );
    if (!response) {
        throw new Error("Reference material not found");
    }
}
