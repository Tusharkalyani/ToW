import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import App from './App.jsx';
import { StudioHandoffProvider } from './context/StudioHandoffContext.jsx';
import './index.css';

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <BrowserRouter>
      <StudioHandoffProvider>
        <App />
      </StudioHandoffProvider>
    </BrowserRouter>
  </React.StrictMode>
);
