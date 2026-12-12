import { AxiosResponse } from "axios";
import { api } from "@/api/api";
import { getURL } from "@/utils";
import {
    ENDPOINT_PEDAGOGICAL_RUBRICS,
    ENDPOINT_PEDAGOGICAL_RUBRICS_SETTINGS,
} from "@/constants/endpoints";
import {
    IPedagogicalRubric,
    IPedagogicalRubricListResponse,
    IPedagogicalRubricUpdate,
    IPlatformSettings,
    TSupportedLanguage,
} from "@/interfaces/pedagogical-rubric";

function unwrapData<T>(response: AxiosResponse<T> | undefined): T {
    if (!response || response.data === undefined) {
        throw new Error("Empty API response");
    }
    return response.data;
}

export async function getPlatformSettings(): Promise<IPlatformSettings> {
    const response = await api.get(ENDPOINT_PEDAGOGICAL_RUBRICS_SETTINGS);
    return unwrapData(response);
}

export async function updatePlatformSettings(
    default_language: TSupportedLanguage
): Promise<IPlatformSettings> {
    const response = await api.put(ENDPOINT_PEDAGOGICAL_RUBRICS_SETTINGS, {
        default_language,
    });
    return unwrapData(response);
}

export async function listPedagogicalRubrics(
    language?: TSupportedLanguage
): Promise<IPedagogicalRubricListResponse> {
    const url = language
        ? getURL(ENDPOINT_PEDAGOGICAL_RUBRICS, { language })
        : ENDPOINT_PEDAGOGICAL_RUBRICS;
    const response = await api.get(url);
    return unwrapData(response);
}

export async function getPedagogicalRubric(
    grade: string,
    language?: TSupportedLanguage
): Promise<IPedagogicalRubric> {
    const base = `${ENDPOINT_PEDAGOGICAL_RUBRICS}/${encodeURIComponent(grade)}`;
    const url = language ? getURL(base, { language }) : base;
    const response = await api.get(url);
    return unwrapData(response);
}

export async function upsertPedagogicalRubric(
    grade: string,
    payload: IPedagogicalRubricUpdate
): Promise<IPedagogicalRubric> {
    const url = `${ENDPOINT_PEDAGOGICAL_RUBRICS}/${encodeURIComponent(grade)}`;
    const response = await api.put(url, payload);
    return unwrapData(response);
}

export async function resetPedagogicalRubric(
    grade: string,
    language: TSupportedLanguage
): Promise<IPedagogicalRubric> {
    const base = `${ENDPOINT_PEDAGOGICAL_RUBRICS}/${encodeURIComponent(grade)}`;
    const url = getURL(base, { language });
    const response = await api.delete(url);
    return unwrapData(response);
}
