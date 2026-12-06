/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string
  readonly VITE_EVALUATOR_API_BASE_URL?: string
  readonly VITE_RESOURCE_WS_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
