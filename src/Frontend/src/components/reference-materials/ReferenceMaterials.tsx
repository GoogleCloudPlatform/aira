'use client';

import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { toast } from "react-toastify";
import axios from "axios";
import {
    Archive,
    ArchiveRestore,
    ExternalLink,
    FileText,
    FileUp,
    Loader2,
    Lock,
    Pencil,
    Plus,
    RefreshCw,
    Search,
    Trash2,
} from "lucide-react";

import { useRBAC } from "@/context/rbac";
import { SCOPE_ADMIN } from "@/constants/rbac";
import {
    IReferenceMaterialDetail,
    IReferenceMaterialListItem,
    ReferenceMaterialStatus,
} from "@/interfaces/reference-material";
import {
    ACCEPTED_REFERENCE_MATERIAL_EXTENSIONS,
    archiveReferenceMaterial,
    createTextReferenceMaterial,
    deleteReferenceMaterial,
    getReferenceMaterialById,
    getReferenceMaterialErrorToastKey,
    getReferenceMaterialViewUrl,
    listReferenceMaterials,
    restoreReferenceMaterial,
    retryReferenceMaterial,
    updateReferenceMaterial,
    uploadReferenceMaterialFile,
    validateReferenceMaterialFile,
} from "@/services/reference-materials";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import {
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from "@/components/ui/select";
import {
    Sheet,
    SheetContent,
    SheetDescription,
    SheetHeader,
    SheetTitle,
} from "@/components/ui/sheet";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import Loading from "@/components/loading/Loading";

const PAGE_SIZE = 10;
const STALE_PROCESSING_MS = 270 * 1000;

const canRetryMaterial = (item: IReferenceMaterialListItem): boolean => {
    if (item.source_type !== "file") return false;
    if (item.status === "failed") return true;
    if (item.status === "processing" && item.updated_at) {
        const updatedAtMs = Date.parse(item.updated_at);
        return Number.isFinite(updatedAtMs) && Date.now() - updatedAtMs >= STALE_PROCESSING_MS;
    }
    return false;
};

const isSilent404Error = (error: unknown): boolean =>
    !axios.isAxiosError(error) &&
    error instanceof Error &&
    error.message === "Reference material not found";

const stripExtension = (filename: string): string => {
    const idx = filename.lastIndexOf(".");
    return idx > 0 ? filename.slice(0, idx) : filename;
};

const ReferenceMaterials: React.FC = () => {
    const t = useTranslations();
    const queryClient = useQueryClient();
    const { hasScopePermission } = useRBAC();
    const isAdmin = hasScopePermission([SCOPE_ADMIN]);

    const [page, setPage] = useState<number>(1);
    const [searchInput, setSearchInput] = useState<string>("");
    const [debouncedQuery, setDebouncedQuery] = useState<string>("");
    const [statusFilter, setStatusFilter] = useState<ReferenceMaterialStatus | "all">("all");
    const [includeArchived, setIncludeArchived] = useState<boolean>(false);

    // Create Text Dialog state
    const [isTextModalOpen, setIsTextModalOpen] = useState<boolean>(false);
    const [textTitle, setTextTitle] = useState<string>("");
    const [textDescription, setTextDescription] = useState<string>("");
    const [textContent, setTextContent] = useState<string>("");

    // Upload File Dialog state
    const [isUploadModalOpen, setIsUploadModalOpen] = useState<boolean>(false);
    const [uploadTitle, setUploadTitle] = useState<string>("");
    const [uploadDescription, setUploadDescription] = useState<string>("");
    const [selectedFile, setSelectedFile] = useState<File | null>(null);
    const [uploadProgress, setUploadProgress] = useState<number>(0);
    const [uploadStage, setUploadStage] = useState<"idle" | "uploading" | "confirming">("idle");

    // Inspect / Edit Sheet state
    const [selectedMaterialId, setSelectedMaterialId] = useState<string | null>(null);
    const [editTitle, setEditTitle] = useState<string>("");
    const [editDescription, setEditDescription] = useState<string>("");
    const [editExtractedText, setEditExtractedText] = useState<string>("");
    const [editSyncedId, setEditSyncedId] = useState<string | null>(null);

    // Hard Delete Confirmation Dialog state
    const [deleteTarget, setDeleteTarget] = useState<IReferenceMaterialListItem | null>(null);

    useEffect(() => {
        const timer = setTimeout(() => {
            setDebouncedQuery(searchInput.trim());
            setPage(1);
        }, 300);
        return () => clearTimeout(timer);
    }, [searchInput]);

    const {
        data: listData,
        isLoading: isLoadingList,
        isError: isListError,
        refetch: refetchList,
    } = useQuery({
        queryKey: [
            "reference-materials",
            page,
            PAGE_SIZE,
            debouncedQuery,
            statusFilter,
            includeArchived,
        ],
        queryFn: () =>
            listReferenceMaterials({
                page,
                page_size: PAGE_SIZE,
                q: debouncedQuery || undefined,
                status: statusFilter === "all" ? undefined : statusFilter,
                include_archived: includeArchived,
            }),
        enabled: isAdmin,
        retry: false,
        refetchInterval: (query) => {
            if (query.state.errorUpdateCount >= 5) return false;
            const items = query.state.data?.items ?? [];
            const hasActiveJob = items.some(
                (item) => item.status === "processing" || item.status === "registering"
            );
            return hasActiveJob ? 3000 : false;
        },
    });

    const {
        data: detailData,
        isLoading: isLoadingDetail,
        isError: isDetailError,
        refetch: refetchDetail,
    } = useQuery<IReferenceMaterialDetail>({
        queryKey: ["reference-material", selectedMaterialId],
        queryFn: () => getReferenceMaterialById(selectedMaterialId as string),
        enabled: isAdmin && Boolean(selectedMaterialId),
        retry: false,
        refetchInterval: (query) => {
            if (query.state.errorUpdateCount >= 5) return false;
            const status = query.state.data?.status;
            return status === "processing" || status === "registering" ? 3000 : false;
        },
    });

    useEffect(() => {
        if (!detailData) return;
        const syncKey = `${detailData.id}:${detailData.updated_at}:${detailData.status}`;
        if (editSyncedId !== syncKey) {
            setEditTitle(detailData.title ?? "");
            setEditDescription(detailData.description ?? "");
            setEditExtractedText(detailData.extracted_text ?? "");
            setEditSyncedId(syncKey);
        }
    }, [detailData, editSyncedId]);

    const invalidateAll = () => {
        queryClient.invalidateQueries({ queryKey: ["reference-materials"] });
        queryClient.invalidateQueries({ queryKey: ["reference-materials-picker"] });
        if (selectedMaterialId) {
            queryClient.invalidateQueries({
                queryKey: ["reference-material", selectedMaterialId],
            });
        }
    };

    const createTextMutation = useMutation({
        mutationFn: () =>
            createTextReferenceMaterial({
                title: textTitle.trim(),
                description: textDescription.trim() || null,
                extracted_text: textContent,
            }),
        onSuccess: () => {
            toast.success(t("toast.success.form.reference_material_created"));
            setTextTitle("");
            setTextDescription("");
            setTextContent("");
            setIsTextModalOpen(false);
            invalidateAll();
        },
        onError: (error: unknown) => {
            if (isSilent404Error(error)) return;
            toast.error(t(getReferenceMaterialErrorToastKey(error)));
        },
    });

    const uploadFileMutation = useMutation({
        mutationFn: async () => {
            if (!selectedFile) {
                throw new Error("No file selected");
            }
            const validation = validateReferenceMaterialFile(selectedFile);
            if (!validation.ok) {
                throw new Error(validation.errorKey);
            }
            setUploadStage("uploading");
            setUploadProgress(0);
            const title = uploadTitle.trim() || stripExtension(selectedFile.name);
            return uploadReferenceMaterialFile({
                title,
                description: uploadDescription.trim() || null,
                file: selectedFile,
                contentType: validation.contentType,
                onProgress: (percent) => {
                    setUploadProgress(percent);
                    if (percent >= 100) {
                        setUploadStage("confirming");
                    }
                },
            });
        },
        onSuccess: () => {
            toast.success(t("toast.success.form.reference_material_created"));
            setUploadTitle("");
            setUploadDescription("");
            setSelectedFile(null);
            setUploadProgress(0);
            setUploadStage("idle");
            setIsUploadModalOpen(false);
            invalidateAll();
        },
        onError: (error: unknown) => {
            setUploadStage("idle");
            setUploadProgress(0);
            queryClient.invalidateQueries({ queryKey: ["reference-materials"] });
            if (isSilent404Error(error)) return;
            if (
                error instanceof Error &&
                error.message.startsWith("toast.errors.form.")
            ) {
                toast.error(t(error.message));
                return;
            }
            toast.error(
                t(
                    getReferenceMaterialErrorToastKey(
                        error,
                        "toast.errors.form.reference_material_upload_failed"
                    )
                )
            );
        },
    });

    const updateMutation = useMutation({
        mutationFn: () => {
            if (!detailData) {
                throw new Error("Missing detail");
            }
            const payload: {
                title?: string;
                description?: string | null;
                extracted_text?: string;
            } = {
                title: editTitle.trim(),
                description: editDescription.trim() || null,
            };
            const canEditText =
                detailData.status === "ready" && !detailData.is_content_locked;
            if (
                canEditText &&
                editExtractedText !== (detailData.extracted_text ?? "")
            ) {
                payload.extracted_text = editExtractedText;
            }
            return updateReferenceMaterial(detailData.id, payload);
        },
        onSuccess: () => {
            toast.success(t("toast.success.form.reference_material_updated"));
            invalidateAll();
        },
        onError: (error: unknown) => {
            if (isSilent404Error(error)) return;
            toast.error(t(getReferenceMaterialErrorToastKey(error)));
        },
    });

    const archiveMutation = useMutation({
        mutationFn: (id: string) => archiveReferenceMaterial(id),
        onSuccess: () => {
            toast.success(t("toast.success.form.reference_material_archived"));
            invalidateAll();
        },
        onError: (error: unknown) => {
            if (isSilent404Error(error)) return;
            toast.error(t(getReferenceMaterialErrorToastKey(error)));
        },
    });

    const restoreMutation = useMutation({
        mutationFn: (id: string) => restoreReferenceMaterial(id),
        onSuccess: () => {
            toast.success(t("toast.success.form.reference_material_restored"));
            invalidateAll();
        },
        onError: (error: unknown) => {
            if (isSilent404Error(error)) return;
            toast.error(t(getReferenceMaterialErrorToastKey(error)));
        },
    });

    const retryMutation = useMutation({
        mutationFn: (id: string) => retryReferenceMaterial(id),
        onSuccess: () => {
            toast.success(t("toast.success.form.reference_material_retried"));
            invalidateAll();
        },
        onError: (error: unknown) => {
            if (isSilent404Error(error)) return;
            toast.error(t(getReferenceMaterialErrorToastKey(error)));
        },
    });

    const deleteMutation = useMutation({
        mutationFn: (id: string) => deleteReferenceMaterial(id),
        onSuccess: () => {
            toast.success(t("toast.success.form.reference_material_deleted"));
            if (deleteTarget && selectedMaterialId === deleteTarget.id) {
                setSelectedMaterialId(null);
            }
            setDeleteTarget(null);
            invalidateAll();
        },
        onError: (error: unknown) => {
            if (isSilent404Error(error)) return;
            toast.error(t(getReferenceMaterialErrorToastKey(error)));
        },
    });

    const handleViewOriginal = async (id: string) => {
        try {
            const { url } = await getReferenceMaterialViewUrl(id);
            window.open(url, "_blank", "noopener,noreferrer");
        } catch (error: unknown) {
            if (isSilent404Error(error)) return;
            toast.error(t(getReferenceMaterialErrorToastKey(error)));
        }
    };

    const renderStatusBadge = (status: ReferenceMaterialStatus) => {
        if (status === "ready") {
            return (
                <Badge className="bg-emerald-100 text-emerald-800 hover:bg-emerald-100 dark:bg-emerald-950/60 dark:text-emerald-200">
                    {t("reference_materials.status_ready")}
                </Badge>
            );
        }
        if (status === "processing" || status === "registering") {
            return (
                <Badge className="inline-flex items-center gap-1 bg-amber-100 text-amber-800 hover:bg-amber-100 dark:bg-amber-950/60 dark:text-amber-200">
                    <Loader2 className="h-3 w-3 animate-spin" />
                    {status === "registering"
                        ? t("reference_materials.status_registering")
                        : t("reference_materials.status_processing")}
                </Badge>
            );
        }
        return (
            <Badge className="bg-red-100 text-red-800 hover:bg-red-100 dark:bg-red-950/60 dark:text-red-200">
                {t("reference_materials.status_failed")}
            </Badge>
        );
    };

    if (!isAdmin) {
        return (
            <div className="sm:container pt-5 2xl:pt-10 text-slate-800 dark:text-slate-100">
                <div className="rounded-lg border border-red-300 bg-red-50 p-6 text-red-800 dark:border-red-800 dark:bg-red-950/40 dark:text-red-200">
                    {t("reference_materials.access_denied")}
                </div>
            </div>
        );
    }

    const items = listData?.items ?? [];
    const totalPages = Math.max(1, listData?.pages ?? 1);
    const canSubmitText =
        textTitle.trim().length > 0 && textContent.trim().length >= 10;
    const canEditExtractedText =
        Boolean(detailData) &&
        detailData?.status === "ready" &&
        !detailData?.is_content_locked;
    const canSaveDetail =
        Boolean(detailData) &&
        editTitle.trim().length > 0 &&
        (!canEditExtractedText || editExtractedText.trim().length >= 10);

    return (
        <div className="sm:container space-y-6 pb-10 pt-5 text-slate-800 dark:text-slate-100 2xl:pt-10">
            <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
                <div>
                    <h1 className="mb-1 text-2xl font-semibold text-primary dark:text-white md:text-3xl">
                        {t("reference_materials.title")}
                    </h1>
                    <p className="text-base text-slate-700 dark:text-slate-300 md:text-lg">
                        {t("reference_materials.subtitle")}
                    </p>
                </div>
                <div className="flex flex-wrap gap-2">
                    <Button
                        type="button"
                        variant="outline"
                        onClick={() => setIsTextModalOpen(true)}
                        className="inline-flex items-center gap-2"
                    >
                        <Plus className="h-4 w-4" />
                        {t("reference_materials.add_text_button")}
                    </Button>
                    <Button
                        type="button"
                        onClick={() => setIsUploadModalOpen(true)}
                        className="inline-flex items-center gap-2"
                    >
                        <FileUp className="h-4 w-4" />
                        {t("reference_materials.upload_file_button")}
                    </Button>
                </div>
            </div>

            <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-700 dark:bg-slate-900">
                <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
                    <div className="relative flex-1">
                        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                        <Input
                            value={searchInput}
                            onChange={(e) => setSearchInput(e.target.value)}
                            placeholder={t("reference_materials.search_placeholder")}
                            className="pl-9"
                        />
                    </div>
                    <div className="flex flex-wrap items-center gap-4">
                        <div className="w-[180px]">
                            <Select
                                value={statusFilter}
                                onValueChange={(value) => {
                                    setStatusFilter(
                                        value as ReferenceMaterialStatus | "all"
                                    );
                                    setPage(1);
                                }}
                            >
                                <SelectTrigger>
                                    <SelectValue
                                        placeholder={t(
                                            "reference_materials.filter_status_label"
                                        )}
                                    />
                                </SelectTrigger>
                                <SelectContent>
                                    <SelectItem value="all">
                                        {t("reference_materials.filter_status_all")}
                                    </SelectItem>
                                    <SelectItem value="ready">
                                        {t("reference_materials.status_ready")}
                                    </SelectItem>
                                    <SelectItem value="processing">
                                        {t("reference_materials.status_processing")}
                                    </SelectItem>
                                    <SelectItem value="failed">
                                        {t("reference_materials.status_failed")}
                                    </SelectItem>
                                </SelectContent>
                            </Select>
                        </div>
                        <div className="flex items-center gap-2">
                            <Switch
                                id="include-archived-switch"
                                checked={includeArchived}
                                onCheckedChange={(checked) => {
                                    setIncludeArchived(checked);
                                    setPage(1);
                                }}
                            />
                            <Label
                                htmlFor="include-archived-switch"
                                className="cursor-pointer text-sm text-slate-700 dark:text-slate-200"
                            >
                                {t("reference_materials.include_archived")}
                            </Label>
                        </div>
                    </div>
                </div>
            </section>

            <section className="overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm dark:border-slate-700 dark:bg-slate-900">
                {isLoadingList ? (
                    <div className="flex items-center justify-center p-10">
                        <Loading style="vertical" text={true} />
                    </div>
                ) : isListError ? (
                    <div className="flex flex-col items-center gap-3 p-8 text-center">
                        <p className="text-sm text-red-700 dark:text-red-300">
                            {t("reference_materials.error_loading")}
                        </p>
                        <Button
                            type="button"
                            variant="outline"
                            onClick={() => refetchList()}
                        >
                            {t("reference_materials.retry_loading")}
                        </Button>
                    </div>
                ) : items.length === 0 ? (
                    <div className="p-10 text-center text-sm text-slate-600 dark:text-slate-300">
                        {t("reference_materials.empty_state")}
                    </div>
                ) : (
                    <div className="overflow-x-auto">
                        <table className="w-full text-left text-sm">
                            <thead className="border-b border-slate-200 bg-slate-50 text-xs uppercase text-slate-600 dark:border-slate-700 dark:bg-slate-800/60 dark:text-slate-300">
                                <tr>
                                    <th className="px-4 py-3">
                                        {t("reference_materials.col_title")}
                                    </th>
                                    <th className="px-4 py-3">
                                        {t("reference_materials.col_source")}
                                    </th>
                                    <th className="px-4 py-3">
                                        {t("reference_materials.col_status")}
                                    </th>
                                    <th className="px-4 py-3">
                                        {t("reference_materials.col_references")}
                                    </th>
                                    <th className="px-4 py-3 text-right">
                                        {t("reference_materials.col_actions")}
                                    </th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-200 dark:divide-slate-700">
                                {items.map((item) => (
                                    <tr
                                        key={item.id}
                                        className="hover:bg-slate-50 dark:hover:bg-slate-800/40"
                                    >
                                        <td className="px-4 py-3">
                                            <div className="flex flex-col gap-1">
                                                <div className="flex flex-wrap items-center gap-2 font-medium text-slate-900 dark:text-slate-100">
                                                    <span>{item.title}</span>
                                                    {item.archived_at && (
                                                        <Badge variant="secondary">
                                                            {t(
                                                                "reference_materials.badge_archived"
                                                            )}
                                                        </Badge>
                                                    )}
                                                    {item.is_content_locked && (
                                                        <Badge
                                                            variant="outline"
                                                            className="inline-flex items-center gap-1"
                                                        >
                                                            <Lock className="h-3 w-3" />
                                                            {t(
                                                                "reference_materials.badge_locked"
                                                            )}
                                                        </Badge>
                                                    )}
                                                </div>
                                                {item.original_filename && (
                                                    <span className="text-xs text-slate-500 dark:text-slate-400">
                                                        {item.original_filename}
                                                    </span>
                                                )}
                                            </div>
                                        </td>
                                        <td className="px-4 py-3 text-slate-700 dark:text-slate-300">
                                            <span className="inline-flex items-center gap-1.5">
                                                <FileText className="h-4 w-4 text-slate-400" />
                                                {item.source_type === "text"
                                                    ? t("reference_materials.source_text")
                                                    : t("reference_materials.source_file")}
                                            </span>
                                        </td>
                                        <td className="px-4 py-3">
                                            {renderStatusBadge(item.status)}
                                        </td>
                                        <td className="px-4 py-3 text-slate-700 dark:text-slate-300">
                                            {item.reference_count}
                                        </td>
                                        <td className="px-4 py-3">
                                            <div className="flex items-center justify-end gap-1">
                                                <Button
                                                    type="button"
                                                    variant="ghost"
                                                    size="sm"
                                                    onClick={() => {
                                                        setEditSyncedId(null);
                                                        setSelectedMaterialId(item.id);
                                                    }}
                                                    title={t(
                                                        "reference_materials.edit_button"
                                                    )}
                                                >
                                                    <Pencil className="h-4 w-4" />
                                                </Button>
                                                {item.source_type === "file" &&
                                                    item.status !== "registering" && (
                                                    <Button
                                                        type="button"
                                                        variant="ghost"
                                                        size="sm"
                                                        onClick={() =>
                                                            handleViewOriginal(item.id)
                                                        }
                                                        title={t(
                                                            "reference_materials.view_original"
                                                        )}
                                                    >
                                                        <ExternalLink className="h-4 w-4" />
                                                    </Button>
                                                )}
                                                {canRetryMaterial(item) && (
                                                    <Button
                                                        type="button"
                                                        variant="ghost"
                                                        size="sm"
                                                        disabled={retryMutation.isPending}
                                                        onClick={() =>
                                                            retryMutation.mutate(item.id)
                                                        }
                                                        title={t(
                                                            "reference_materials.retry_button"
                                                        )}
                                                    >
                                                        <RefreshCw className="h-4 w-4" />
                                                    </Button>
                                                )}
                                                {item.archived_at ? (
                                                    <Button
                                                        type="button"
                                                        variant="ghost"
                                                        size="sm"
                                                        disabled={restoreMutation.isPending}
                                                        onClick={() =>
                                                            restoreMutation.mutate(item.id)
                                                        }
                                                        title={t(
                                                            "reference_materials.restore_button"
                                                        )}
                                                    >
                                                        <ArchiveRestore className="h-4 w-4" />
                                                    </Button>
                                                ) : (
                                                    <Button
                                                        type="button"
                                                        variant="ghost"
                                                        size="sm"
                                                        disabled={archiveMutation.isPending}
                                                        onClick={() =>
                                                            archiveMutation.mutate(item.id)
                                                        }
                                                        title={t(
                                                            "reference_materials.archive_button"
                                                        )}
                                                    >
                                                        <Archive className="h-4 w-4" />
                                                    </Button>
                                                )}
                                                <Button
                                                    type="button"
                                                    variant="ghost"
                                                    size="sm"
                                                    disabled={item.reference_count > 0}
                                                    onClick={() => setDeleteTarget(item)}
                                                    title={
                                                        item.reference_count > 0
                                                            ? t(
                                                                "reference_materials.delete_in_use_tooltip"
                                                            )
                                                            : t(
                                                                "reference_materials.delete_button"
                                                            )
                                                    }
                                                    className="text-red-600 hover:text-red-700 disabled:text-slate-400"
                                                >
                                                    <Trash2 className="h-4 w-4" />
                                                </Button>
                                            </div>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                )}

                {totalPages > 1 && (
                    <div className="flex items-center justify-between border-t border-slate-200 px-4 py-3 text-sm dark:border-slate-700">
                        <span>
                            {t("reference_materials.page_indicator", {
                                page,
                                pages: totalPages,
                            })}
                        </span>
                        <div className="flex gap-2">
                            <Button
                                type="button"
                                variant="outline"
                                size="sm"
                                disabled={page <= 1}
                                onClick={() => setPage((p) => Math.max(1, p - 1))}
                            >
                                {t("reference_materials.previous_page")}
                            </Button>
                            <Button
                                type="button"
                                variant="outline"
                                size="sm"
                                disabled={page >= totalPages}
                                onClick={() =>
                                    setPage((p) => Math.min(totalPages, p + 1))
                                }
                            >
                                {t("reference_materials.next_page")}
                            </Button>
                        </div>
                    </div>
                )}
            </section>

            {/* Paste Text Modal */}
            <Dialog open={isTextModalOpen} onOpenChange={setIsTextModalOpen}>
                <DialogContent className="sm:max-w-xl text-slate-800 dark:text-slate-100">
                    <DialogHeader>
                        <DialogTitle>
                            {t("reference_materials.modal_text_title")}
                        </DialogTitle>
                        <DialogDescription>
                            {t("reference_materials.modal_text_subtitle")}
                        </DialogDescription>
                    </DialogHeader>
                    <div className="space-y-4">
                        <div className="space-y-1">
                            <Label htmlFor="rm-text-title">
                                {t("reference_materials.field_title")}
                            </Label>
                            <Input
                                id="rm-text-title"
                                value={textTitle}
                                onChange={(e) => setTextTitle(e.target.value)}
                                placeholder={t(
                                    "reference_materials.field_title_placeholder"
                                )}
                                maxLength={255}
                            />
                        </div>
                        <div className="space-y-1">
                            <Label htmlFor="rm-text-description">
                                {t("reference_materials.field_description")}
                            </Label>
                            <Input
                                id="rm-text-description"
                                value={textDescription}
                                onChange={(e) => setTextDescription(e.target.value)}
                                placeholder={t(
                                    "reference_materials.field_description_placeholder"
                                )}
                                maxLength={1000}
                            />
                        </div>
                        <div className="space-y-1">
                            <Label htmlFor="rm-text-content">
                                {t("reference_materials.field_extracted_text")}
                            </Label>
                            <Textarea
                                id="rm-text-content"
                                value={textContent}
                                onChange={(e) => setTextContent(e.target.value)}
                                placeholder={t(
                                    "reference_materials.field_extracted_text_placeholder"
                                )}
                                rows={8}
                            />
                            <p className="text-xs text-slate-500 dark:text-slate-400">
                                {t("reference_materials.min_text_hint")}
                            </p>
                        </div>
                    </div>
                    <DialogFooter>
                        <Button
                            type="button"
                            variant="outline"
                            onClick={() => setIsTextModalOpen(false)}
                        >
                            {t("reference_materials.cancel")}
                        </Button>
                        <Button
                            type="button"
                            disabled={!canSubmitText || createTextMutation.isPending}
                            onClick={() => createTextMutation.mutate()}
                        >
                            {createTextMutation.isPending && (
                                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                            )}
                            {t("reference_materials.create_button")}
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>

            {/* Upload File Modal */}
            <Dialog
                open={isUploadModalOpen}
                onOpenChange={(open) => {
                    if (!uploadFileMutation.isPending) {
                        setIsUploadModalOpen(open);
                    }
                }}
            >
                <DialogContent className="sm:max-w-xl text-slate-800 dark:text-slate-100">
                    <DialogHeader>
                        <DialogTitle>
                            {t("reference_materials.modal_upload_title")}
                        </DialogTitle>
                        <DialogDescription>
                            {t("reference_materials.modal_upload_subtitle")}
                        </DialogDescription>
                    </DialogHeader>
                    <div className="space-y-4">
                        <div className="space-y-1">
                            <Label htmlFor="rm-upload-file">
                                {t("reference_materials.field_file")}
                            </Label>
                            <Input
                                id="rm-upload-file"
                                type="file"
                                accept={ACCEPTED_REFERENCE_MATERIAL_EXTENSIONS}
                                disabled={uploadFileMutation.isPending}
                                onChange={(e) => {
                                    const file = e.target.files?.[0] ?? null;
                                    setSelectedFile(file);
                                    if (file && !uploadTitle.trim()) {
                                        setUploadTitle(stripExtension(file.name));
                                    }
                                }}
                            />
                            <p className="text-xs text-slate-500 dark:text-slate-400">
                                {t("reference_materials.supported_formats_hint")}
                            </p>
                        </div>
                        <div className="space-y-1">
                            <Label htmlFor="rm-upload-title">
                                {t("reference_materials.field_title")}
                            </Label>
                            <Input
                                id="rm-upload-title"
                                value={uploadTitle}
                                disabled={uploadFileMutation.isPending}
                                onChange={(e) => setUploadTitle(e.target.value)}
                                placeholder={t(
                                    "reference_materials.field_title_placeholder"
                                )}
                                maxLength={255}
                            />
                        </div>
                        <div className="space-y-1">
                            <Label htmlFor="rm-upload-description">
                                {t("reference_materials.field_description")}
                            </Label>
                            <Input
                                id="rm-upload-description"
                                value={uploadDescription}
                                disabled={uploadFileMutation.isPending}
                                onChange={(e) => setUploadDescription(e.target.value)}
                                placeholder={t(
                                    "reference_materials.field_description_placeholder"
                                )}
                                maxLength={1000}
                            />
                        </div>
                        {uploadFileMutation.isPending && (
                            <div className="space-y-2">
                                <p className="text-xs text-slate-600 dark:text-slate-300">
                                    {uploadStage === "confirming"
                                        ? t("reference_materials.confirming_upload")
                                        : `${t("reference_materials.uploading_progress")} ${uploadProgress}%`}
                                </p>
                                <Progress value={uploadProgress} />
                            </div>
                        )}
                    </div>
                    <DialogFooter>
                        <Button
                            type="button"
                            variant="outline"
                            disabled={uploadFileMutation.isPending}
                            onClick={() => setIsUploadModalOpen(false)}
                        >
                            {t("reference_materials.cancel")}
                        </Button>
                        <Button
                            type="button"
                            disabled={!selectedFile || uploadFileMutation.isPending}
                            onClick={() => uploadFileMutation.mutate()}
                        >
                            {uploadFileMutation.isPending && (
                                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                            )}
                            {t("reference_materials.upload_button")}
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>

            {/* Inspect / Edit Sheet */}
            <Sheet
                open={Boolean(selectedMaterialId)}
                onOpenChange={(open) => {
                    if (!open) {
                        setSelectedMaterialId(null);
                        setEditSyncedId(null);
                    }
                }}
            >
                <SheetContent className="w-full overflow-y-auto sm:max-w-2xl text-slate-800 dark:text-slate-100">
                    <SheetHeader>
                        <SheetTitle>
                            {t("reference_materials.sheet_title")}
                        </SheetTitle>
                        <SheetDescription>
                            {t("reference_materials.sheet_subtitle")}
                        </SheetDescription>
                    </SheetHeader>

                    {isLoadingDetail ? (
                        <div className="flex items-center justify-center p-10">
                            <Loading style="vertical" text={true} />
                        </div>
                    ) : isDetailError || !detailData ? (
                        <div className="flex flex-col items-center gap-3 p-8 text-center">
                            <p className="text-sm text-red-700 dark:text-red-300">
                                {t("reference_materials.error_loading")}
                            </p>
                            <Button
                                type="button"
                                variant="outline"
                                onClick={() => refetchDetail()}
                            >
                                {t("reference_materials.retry_loading")}
                            </Button>
                        </div>
                    ) : (
                        <div className="mt-6 space-y-5">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                                <div className="flex flex-wrap items-center gap-2">
                                    {renderStatusBadge(detailData.status)}
                                    {detailData.archived_at && (
                                        <Badge variant="secondary">
                                            {t("reference_materials.badge_archived")}
                                        </Badge>
                                    )}
                                    {detailData.is_content_locked && (
                                        <Badge
                                            variant="outline"
                                            className="inline-flex items-center gap-1"
                                        >
                                            <Lock className="h-3 w-3" />
                                            {t("reference_materials.badge_locked")}
                                        </Badge>
                                    )}
                                </div>
                                <div className="flex flex-wrap gap-2">
                                    {detailData.source_type === "file" &&
                                        detailData.status !== "registering" && (
                                        <Button
                                            type="button"
                                            variant="outline"
                                            size="sm"
                                            onClick={() =>
                                                handleViewOriginal(detailData.id)
                                            }
                                            className="inline-flex items-center gap-1.5"
                                        >
                                            <ExternalLink className="h-4 w-4" />
                                            {t("reference_materials.view_original")}
                                        </Button>
                                    )}
                                    {canRetryMaterial(detailData) && (
                                        <Button
                                            type="button"
                                            variant="outline"
                                            size="sm"
                                            disabled={retryMutation.isPending}
                                            onClick={() =>
                                                retryMutation.mutate(detailData.id)
                                            }
                                            className="inline-flex items-center gap-1.5"
                                        >
                                            <RefreshCw className="h-4 w-4" />
                                            {t("reference_materials.retry_button")}
                                        </Button>
                                    )}
                                </div>
                            </div>

                            {detailData.is_content_locked && (
                                <div
                                    role="status"
                                    className="rounded-md border border-amber-300 bg-amber-50 p-3 text-xs text-amber-800 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200"
                                >
                                    {t("reference_materials.locked_banner")}
                                </div>
                            )}

                            {detailData.status === "failed" && detailData.error_message && (
                                <div
                                    role="alert"
                                    className="rounded-md border border-red-300 bg-red-50 p-3 text-xs text-red-800 dark:border-red-700 dark:bg-red-950/40 dark:text-red-200"
                                >
                                    <p className="font-semibold">
                                        {t("reference_materials.error_details_label")}
                                    </p>
                                    <p className="mt-1">{detailData.error_message}</p>
                                </div>
                            )}

                            <div className="space-y-1">
                                <Label htmlFor="rm-edit-title">
                                    {t("reference_materials.field_title")}
                                </Label>
                                <Input
                                    id="rm-edit-title"
                                    value={editTitle}
                                    onChange={(e) => setEditTitle(e.target.value)}
                                    maxLength={255}
                                />
                            </div>

                            <div className="space-y-1">
                                <Label htmlFor="rm-edit-description">
                                    {t("reference_materials.field_description")}
                                </Label>
                                <Input
                                    id="rm-edit-description"
                                    value={editDescription}
                                    onChange={(e) => setEditDescription(e.target.value)}
                                    maxLength={1000}
                                />
                            </div>

                            <div className="space-y-1">
                                <Label htmlFor="rm-edit-extracted-text">
                                    {t("reference_materials.field_extracted_text")}
                                </Label>
                                {detailData.status !== "ready" && (
                                    <p className="text-xs text-slate-500 dark:text-slate-400">
                                        {t("reference_materials.not_ready_edit_notice")}
                                    </p>
                                )}
                                <Textarea
                                    id="rm-edit-extracted-text"
                                    value={editExtractedText}
                                    onChange={(e) =>
                                        setEditExtractedText(e.target.value)
                                    }
                                    disabled={!canEditExtractedText}
                                    placeholder={t(
                                        "reference_materials.no_extracted_text"
                                    )}
                                    rows={12}
                                />
                            </div>

                            <div className="flex justify-end gap-2 pt-2">
                                <Button
                                    type="button"
                                    variant="outline"
                                    onClick={() => setSelectedMaterialId(null)}
                                >
                                    {t("reference_materials.close")}
                                </Button>
                                <Button
                                    type="button"
                                    disabled={!canSaveDetail || updateMutation.isPending}
                                    onClick={() => updateMutation.mutate()}
                                >
                                    {updateMutation.isPending && (
                                        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                                    )}
                                    {t("reference_materials.save_changes")}
                                </Button>
                            </div>
                        </div>
                    )}
                </SheetContent>
            </Sheet>

            {/* Hard Delete Confirmation Dialog */}
            <Dialog
                open={Boolean(deleteTarget)}
                onOpenChange={(open) => {
                    if (!open) setDeleteTarget(null);
                }}
            >
                <DialogContent className="sm:max-w-md text-slate-800 dark:text-slate-100">
                    <DialogHeader>
                        <DialogTitle>
                            {t("reference_materials.delete_confirm_title")}
                        </DialogTitle>
                        <DialogDescription>
                            {t("reference_materials.delete_confirm_description")}
                        </DialogDescription>
                    </DialogHeader>
                    <DialogFooter>
                        <Button
                            type="button"
                            variant="outline"
                            onClick={() => setDeleteTarget(null)}
                        >
                            {t("reference_materials.cancel")}
                        </Button>
                        <Button
                            type="button"
                            variant="destructive"
                            disabled={deleteMutation.isPending}
                            onClick={() =>
                                deleteTarget && deleteMutation.mutate(deleteTarget.id)
                            }
                        >
                            {deleteMutation.isPending && (
                                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                            )}
                            {t("reference_materials.delete_button")}
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>
        </div>
    );
};

export default ReferenceMaterials;
