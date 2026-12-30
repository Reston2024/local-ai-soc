/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_TOKEN?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}

declare module 'cytoscape-fcose' {
  const fcose: import('cytoscape').Ext
  export default fcose
}

declare module 'cytoscape-dagre' {
  const dagre: import('cytoscape').Ext
  export default dagre
}

declare module 'leaflet-polylinedecorator' {}

