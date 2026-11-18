import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'node:path'
const settings=loadEnv('development',path.resolve(import.meta.dirname,'..'),'MOMENT_')
const backend={target:`http://127.0.0.1:${settings.MOMENT_PORT || '4176'}`,changeOrigin:true}
export default defineConfig({plugins:[react(),tailwindcss()],resolve:{alias:{'@':path.resolve(import.meta.dirname,'./src')}},server:{host:'127.0.0.1',port:4174,proxy:{'/media':backend,'/api':backend,'/examples':backend}}})
