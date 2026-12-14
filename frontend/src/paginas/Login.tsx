import { Button, Card, CardHeader, FlexBox, Label, MessageStrip, Option, Select, Text, Title } from '@ui5/webcomponents-react';
import { useEffect, useState } from 'react';
import { MensajeError } from '../componentes/Comunes';
import { post } from '../lib/api';
import { useSesion } from '../lib/sesion';

export default function Login() {
  const { recargar } = useSesion();
  const [config, setConfig] = useState<{ autenticacion: string; unidad: string } | null>(null);
  const [demo, setDemo] = useState<{ username: string; nombre: string; roles: string[] }[]>([]);
  const [usuario, setUsuario] = useState('');
  const [error, setError] = useState<Error | null>(null);

  useEffect(() => {
    void fetch('/api/config').then((r) => r.json()).then(async (c) => {
      setConfig(c);
      if (c.autenticacion === 'dev') {
        const u = await fetch('/api/auth/usuarios-demo').then((r) => r.json());
        setDemo(u);
        setUsuario(u.find((x: any) => x.username === 'jefe.milagro')?.username ?? u[0]?.username ?? '');
      }
    }).catch(() => setError(new Error('No se pudo contactar al servidor')));
  }, []);

  const entrarDev = async () => {
    try {
      await post('/auth/dev-login', { username: usuario });
      sessionStorage.setItem('ir_a_vista', '1');
      await recargar();
    } catch (e) {
      setError(e as Error);
    }
  };

  return (
    <FlexBox justifyContent="Center" alignItems="Center" style={{ minHeight: '100vh', padding: '1rem' }}>
      <Card style={{ width: 'min(28rem, 100%)' }} header={
        <CardHeader titleText="Gestión Técnica" subtitleText={`CNEL EP — ${config?.unidad ?? 'UN Milagro'}`}
          avatar={<img src="/icono.svg" alt="" style={{ width: 40 }} />} />}>
        <FlexBox direction="Column" style={{ padding: '1rem', gap: '0.75rem' }}>
          <Title level="H5">Gestión de activos y operaciones de distribución</Title>
          {config?.autenticacion === 'oidc' && (
            <>
              <Text>Ingrese con su cuenta institucional. Se solicitará el segundo factor de autenticación.</Text>
              <Button design="Emphasized" onClick={() => (window.location.href = '/api/auth/login')}>Ingresar</Button>
            </>
          )}
          {config?.autenticacion === 'dev' && (
            <>
              <MessageStrip design="Critical" hideCloseButton>
                Modo de desarrollo: usuarios de prueba con datos ficticios. En producción se usa Keycloak con 2FA.
              </MessageStrip>
              <Label for="usuario-demo">Usuario de prueba</Label>
              <Select id="usuario-demo" onChange={(e: any) => setUsuario(e.detail.selectedOption.value)}>
                {demo.map((u) => (
                  <Option key={u.username} value={u.username} selected={u.username === usuario}>
                    {u.nombre} — {u.roles.join(', ')}
                  </Option>
                ))}
              </Select>
              <Button design="Emphasized" onClick={entrarDev} disabled={!usuario}>Ingresar</Button>
            </>
          )}
          <MensajeError error={error} />
        </FlexBox>
      </Card>
    </FlexBox>
  );
}
