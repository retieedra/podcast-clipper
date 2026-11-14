import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'node:path'
export default defineConfig({plugins:[react(),tailwindcss()],resolve:{alias:{'@':path.resolve(import.meta.dirname,'./src')}},server:{host:'127.0.0.1',port:4174,proxy:{'/media':'http://127.0.0.1:4173','/api':'http://127.0.0.1:4173','/examples':'http://127.0.0.1:4173'}}})
