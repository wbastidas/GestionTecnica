import 'react';
declare module 'react' {
  // eslint-disable-next-line @typescript-eslint/no-namespace
  namespace JSX {
    interface IntrinsicElements {
      'ui5-icon': { name: string; style?: React.CSSProperties };
    }
  }
}
