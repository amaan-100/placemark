import { createRoot } from 'react-dom/client';
import App from './App';
import { installFocusScroll } from './utils/focus-scroll';
import './index.css';

const rootElement = document.getElementById('root');
if (!rootElement) {
  throw new Error('Root element not found.');
}

installFocusScroll();

createRoot(rootElement).render(<App />);
