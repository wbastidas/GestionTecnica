import '@ui5/webcomponents-react/dist/Assets.js';
import '@ui5/webcomponents-icons/dist/AllIcons.js';
import { setLanguage } from '@ui5/webcomponents-base/dist/config/Language.js';
import { setTheme } from '@ui5/webcomponents-base/dist/config/Theme.js';
import { ThemeProvider } from '@ui5/webcomponents-react';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import App from './App';
import { ProveedorAvisos } from './componentes/Comunes';
import { ProveedorSesion } from './lib/sesion';
import './fuentes.css';
import './estilos.css';

void setTheme('sap_horizon');
void setLanguage('es');

createRoot(document.getElementById('raiz')!).render(
  <StrictMode>
    <ThemeProvider>
      <BrowserRouter>
        <ProveedorSesion>
          <ProveedorAvisos>
            <App />
          </ProveedorAvisos>
        </ProveedorSesion>
      </BrowserRouter>
    </ThemeProvider>
  </StrictMode>,
);
