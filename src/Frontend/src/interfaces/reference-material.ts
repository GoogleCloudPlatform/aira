export type ReferenceMaterialStatus =
    | 'registering'
    | 'processing'
    | 'ready'
    | 'failed';

export type ReferenceMaterialSourceType = 'text' | 'file';

export interface IReferenceMaterialSummary {
    id: string;
    title: string;
    source_type: ReferenceMaterialSourceType;
    status: ReferenceMaterialStatus;
    original_filename?: string | null;
    content_type?: string | null;
    archived_at?: string | null;
}

export interface IReferenceMaterialListItem extends IReferenceMaterialSummary {
    description?: string | null;
    size_bytes?: number | null;
    error_message?: string | null;
    reference_count: number;
    is_content_locked: boolean;
    created_at: string;
    updated_at: string;
}

export interface IReferenceMaterialDetail extends IReferenceMaterialListItem {
    extracted_text?: string | null;
}

export interface IReferenceMaterialsListResponse {
    items: IReferenceMaterialListItem[];
    total: number;
    pages: number;
    current_page: number;
}

export interface IReferenceMaterialRegisterUploadResponse {
    id: string;
    title: string;
    content_type: string;
    signed_url: string;
    status: ReferenceMaterialStatus;
}

export interface IReferenceMaterialViewResponse {
    url: string;
}
