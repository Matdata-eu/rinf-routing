declare const __APP_VERSION__: string;

interface ImportMetaEnv {
  /** RINF Describe page of an element: a template with {iri} and {env} (README, Quick start). */
  readonly VITE_DESCRIBE_URL?: string;
}

declare module 'virtual:whats-new' {
  const releases: { version: string | null; date: string | null; items: { kind: string; text: string }[]; more: number }[];
  export default releases;
}
