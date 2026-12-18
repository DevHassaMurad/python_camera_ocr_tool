import { createRoot } from 'react-dom/client'
import Root from './Root.jsx'
import '@fontsource-variable/inter'
import '@fontsource-variable/jetbrains-mono'
import '@fontsource/barlow-condensed/600.css'
import '@fontsource/barlow-condensed/700.css'
import './styles.css'

createRoot(document.getElementById('root')).render(<Root />)
