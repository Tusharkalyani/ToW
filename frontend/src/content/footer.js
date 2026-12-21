import { resolveApiUrl } from '../api/client.js';
import {
  GITHUB_ISSUES_URL,
  GITHUB_PROFILE_URL,
  GITHUB_REPO_URL,
} from './landing.js';

export function getFooterColumns() {
  return [
    {
      heading: 'Product',
      links: [
        { label: 'Open Studio', to: '/studio' },
        { label: 'Features', to: '/#features' },
        {
          label: 'Calibration Sheet',
          href: resolveApiUrl('/api/calibration/template?format=pdf'),
          external: true,
        },
        { label: 'About', to: '/about' },
      ],
    },
    {
      heading: 'Resources',
      links: [
        { label: 'How it works', to: '/#how' },
        { label: 'FAQ', to: '/#faq' },
        {
          label: 'Source Code',
          href: GITHUB_REPO_URL,
          external: true,
        },
      ],
    },
    {
      heading: 'Legal',
      links: [
        { label: 'Privacy', to: '/privacy' },
        { label: 'Terms', to: '/terms' },
      ],
    },
    {
      heading: 'Contact',
      links: [
        {
          label: 'GitHub Issues',
          href: GITHUB_ISSUES_URL,
          external: true,
        },
        {
          label: 'GitHub Profile',
          href: GITHUB_PROFILE_URL,
          external: true,
        },
      ],
    },
  ];
}
