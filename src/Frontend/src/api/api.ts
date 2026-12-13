import axios, { AxiosResponse, AxiosError, InternalAxiosRequestConfig } from "axios";
// import Router from "next/router";
import { redirect } from 'next/navigation';
import Alert from "@/classes/Alert";
import { refreshToken } from "@/services/auth";
import { auth } from "@/libs/firebase/firebase";
import { IAuthSigninResponse } from "@/interfaces/auth";
import { getErrors } from "@/utils";
import { ALERT_ERROR } from "@/constants/alerts";
import { ENDPOINT_AUTH_REFRESH, ENDPOINT_AUTH_TOKEN } from "@/constants/endpoints";
import { Auth } from "firebase/auth";
import { IErrorResponse } from "@/interfaces/error";
import { getCookie, setCookie } from "@/utils/auth";
import Router from "next/router";

const abortController = new AbortController();

const api = axios.create({
    baseURL: process.env.NEXT_PUBLIC_API_URL,
    headers: {
        "Access-Control-Allow-Origin": "*",
    },
    signal: abortController.signal,
});

interface IRetryableRequestConfig extends InternalAxiosRequestConfig {
    _retry?: boolean;
}

const remakeRequest = async (config: IRetryableRequestConfig): Promise<AxiosResponse | null> => {
    const { method, url, data, params, headers, responseType, paramsSerializer } = config;

    if (!method || !url) return null;

    const retryOptions: Partial<IRetryableRequestConfig> = {
        params,
        headers,
        responseType,
        paramsSerializer,
        _retry: true,
    };

    try {
        switch (method.toUpperCase()) {
            case "GET":
                return await api.get(url, retryOptions);
            case "PATCH":
                return await api.patch(url, data, retryOptions);
            case "PUT":
                return await api.put(url, data, retryOptions);
            case "POST":
                return await api.post(url, data, retryOptions);
            case "DELETE":
                return await api.delete(url, retryOptions);
            default:
                return null;
        }
    } catch (error) {
        if (process.env.NODE_ENV === "development") console.error(error);
        throw error; // Re-throw the error to be caught by the calling code
    }
};

api.interceptors.request.use(
    async (request: InternalAxiosRequestConfig) => {
        if (typeof window !== "undefined") {
            const cookiedToken = getCookie('token');
            const cookiedRefreshToken = getCookie('refresh_token');
            const token = request.url?.includes(ENDPOINT_AUTH_REFRESH) ? cookiedRefreshToken : cookiedToken;
            if (token) request.headers['Authorization'] = `Bearer ${token}`;
        }
        return request;
    },
    (error: AxiosError) => {
        console.error(error);
        return Promise.reject(error);
    }
);

api.interceptors.response.use(
    (response: AxiosResponse) => {
        // Any status code that lies within the range of 2xx causes this function to trigger
        // Do something with response data
        return response;
    },
    async (error: AxiosError) => {
        // Any status codes that fall outside the range of 2xx cause this function to trigger
        // Do something with response error

        if (!error.response || !error.response.data) return Promise.reject(error);

        const { config } = error.response;
        let data: any = error.response.data;
        const contentType = String(
            error.response.headers?.['content-type'] ??
            error.response.headers?.['Content-Type'] ??
            ''
        ).toLowerCase();
        if (typeof data === 'string' && contentType.includes('application/json')) {
            try {
                data = JSON.parse(data);
                error.response.data = data;
            } catch {
                // Keep raw text payload if JSON parsing fails
            }
        }
        const status = error.response?.status || 500;

        if ((data as IErrorResponse).detail) {
            if (process.env.NODE_ENV === 'development') getErrors((data as IErrorResponse).detail);
            return Promise.reject(error);
        }

        if (status === 500) return Promise.reject(error);

        if (status === 400) {
            const { code, message } = data as IErrorResponse;
            if (process.env.NODE_ENV === 'development') getErrors([data]);
            return Promise.reject(error);
        }

        if (status === 401) {
            const retryConfig = config as IRetryableRequestConfig;
            if (retryConfig.url?.includes(ENDPOINT_AUTH_REFRESH)) {
                console.warn('[EXPIRED TOKEN]: Redirecting...');
                if (typeof window !== "undefined") window.location.replace('/');
                return Promise.reject(error);
            }

            if (retryConfig._retry || retryConfig.url?.includes(ENDPOINT_AUTH_TOKEN)) {
                return Promise.reject(error);
            }

            const response: IAuthSigninResponse | null = await refreshToken(auth as Auth);
            if (!response) {
                new Alert().alert(ALERT_ERROR, 'error_api');
                return Promise.reject(error);
            }

            let email = "";
            const cookiedUser: string | null = getCookie('user');
            if (cookiedUser) {
                try {
                    email = JSON.parse(cookiedUser).email ?? "";
                } catch {
                    email = "";
                }
            }

            const { access_token, refresh_token, id, scopes, user_name, user_id } = response;
            const user = { uid: id, scopes, user_name, email: email, user_id };

            setCookie('user', JSON.stringify(user));
            setCookie('token', access_token);
            setCookie('refresh_token', refresh_token);

            retryConfig._retry = true;
            const retryResponse = await remakeRequest(retryConfig);
            if (!retryResponse) return Promise.reject(error);

            return retryResponse;
        }

        if (status === 404) {
            const { code, message } = data as IErrorResponse;
            getErrors([data]);
            if (config.url?.includes(ENDPOINT_AUTH_REFRESH)) {
                //Router.push('/');
                return Promise.reject();
            }
            return Promise.resolve();
        }

        return Promise.reject(error);
    }
);

export { api, abortController };