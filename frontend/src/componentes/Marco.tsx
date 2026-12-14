// Marco de la aplicación: ShellBar + navegación lateral (Fiori), notificaciones y estado de la bandeja sin conexión.
import {
  Button,
  List,
  ListItemStandard,
  NavigationLayout,
  NotificationList,
  NotificationListItem,
  Popover,
  ShellBar,
  ShellBarItem,
  SideNavigation,
  SideNavigationItem,
  SideNavigationSubItem,
  Avatar,
  MessageStrip,
} from '@ui5/webcomponents-react';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { post } from '../lib/api';
import { descartar, pendientes, sincronizar, type Pendiente } from '../lib/bandeja';
import { fechaHora } from '../lib/formato';
import { useDatos, useEnLinea } from '../lib/hooks';
import { useSesion } from '../lib/sesion';
import { aplicarTema, temaGuardado, TEMAS, type Tema } from '../lib/tema';

interface Entrada {
  texto: string;
  icono: string;
  ruta?: string;
  permisos: string[];
  hijos?: { texto: string; ruta: string; permisos: string[] }[];
}

const MENU: Entrada[] = [
  { texto: 'Inicio', icono: 'home', ruta: '/', permisos: [] },
  { texto: 'Transformadores', icono: 'energy-saving-lightbulb', permisos: ['trafo.ver'], hijos: [
    { texto: 'Inventario', ruta: '/transformadores', permisos: ['trafo.ver'] },
    { texto: 'Ingreso a bodega', ruta: '/transformadores/ingreso', permisos: ['trafo.ingreso'] },
    { texto: 'Movimientos por revisar', ruta: '/transformadores/movimientos', permisos: ['trafo.aprobar_movimiento'] },
    { texto: 'Bajas', ruta: '/transformadores/bajas', permisos: ['trafo.solicitar_baja', 'trafo.baja_jefe', 'trafo.baja_director'] },
  ] },
  { texto: 'Sincronización SIG', icono: 'synchronize', permisos: ['sig.ver'], hijos: [
    { texto: 'Alarmas', ruta: '/sig/alarmas', permisos: ['sig.ver'] },
    { texto: 'Solicitudes al Área SIG', ruta: '/sig/solicitudes', permisos: ['sig.ver'] },
    { texto: 'Ejecuciones', ruta: '/sig/ejecuciones', permisos: ['sig.ver'] },
  ] },
  { texto: 'Analítica', icono: 'business-objects-experience', permisos: ['carga.ver', 'riesgo.ver'], hijos: [
    { texto: 'Cargabilidad', ruta: '/cargabilidad', permisos: ['carga.ver'] },
    { texto: 'Riesgo de falla', ruta: '/riesgo', permisos: ['riesgo.ver'] },
    { texto: 'Termografías', ruta: '/termografias', permisos: ['riesgo.ver', 'termografia.registrar'] },
  ] },
  { texto: 'Operaciones', icono: 'shipping-status', permisos: ['reporte.ver', 'reporte.registrar', 'ot.ver'], hijos: [
    { texto: 'Mis órdenes de trabajo', ruta: '/mis-ot', permisos: ['reporte.registrar'] },
    { texto: 'Reporte diario', ruta: '/reportes', permisos: ['reporte.ver', 'reporte.registrar'] },
    { texto: 'Órdenes de trabajo', ruta: '/ot', permisos: ['ot.ver'] },
    { texto: 'Seguridad industrial', ruta: '/seguridad', permisos: ['seg.registrar', 'seg.aprobar'] },
  ] },
  { texto: 'Horas extras', icono: 'time-overtime', permisos: ['he.solicitar', 'he.ver', 'he.aprobar_jefe', 'he.exportar'], hijos: [
    { texto: 'Solicitudes', ruta: '/horas-extras', permisos: ['he.solicitar', 'he.ver', 'he.aprobar_jefe'] },
    { texto: 'Exportar a Talento Humano', ruta: '/horas-extras/exportar', permisos: ['he.exportar'] },
  ] },
  { texto: 'Incidentes', icono: 'alert', permisos: ['inc.ver', 'inc.reportar', 'inc.cuadrilla'], hijos: [
    { texto: 'Reportar incidente', ruta: '/incidentes/nuevo', permisos: ['inc.reportar'] },
    { texto: 'Bandeja', ruta: '/incidentes', permisos: ['inc.ver', 'inc.cuadrilla'] },
    { texto: 'Tablero', ruta: '/incidentes/tablero', permisos: ['inc.ver'] },
  ] },
  { texto: 'Contratación pública', icono: 'document-text', permisos: ['contratos.ver', 'contratos.gestionar', 'contratos.revisar'], hijos: [
    { texto: 'Procesos', ruta: '/contratacion', permisos: ['contratos.ver', 'contratos.gestionar', 'contratos.revisar'] },
    { texto: 'Tablero', ruta: '/contratacion/tablero', permisos: ['contratos.ver', 'contratos.gestionar', 'contratos.revisar'] },
    { texto: 'Procedimientos y requisitos', ruta: '/contratacion/catalogo', permisos: ['contratos.ver', 'contratos.gestionar', 'contratos.revisar'] },
  ] },
  { texto: 'Administración', icono: 'action-settings', permisos: ['admin.usuarios', 'admin.parametros', 'admin.conectores', 'admin.catalogos', 'auditoria.ver'], hijos: [
    { texto: 'Usuarios y roles', ruta: '/admin/usuarios', permisos: ['admin.usuarios'] },
    { texto: 'Parámetros', ruta: '/admin/parametros', permisos: ['admin.parametros'] },
    { texto: 'Catálogos', ruta: '/admin/catalogos', permisos: ['admin.catalogos'] },
    { texto: 'Conectores', ruta: '/admin/conectores', permisos: ['admin.conectores'] },
    { texto: 'Auditoría', ruta: '/admin/auditoria', permisos: ['auditoria.ver'] },
  ] },
];

export default function Marco({ children }: { children: ReactNode }) {
  const { usuario, tiene, salir } = useSesion();
  const nav = useNavigate();
  const loc = useLocation();
  const enLinea = useEnLinea();
  const [colapsado, setColapsado] = useState(window.innerWidth < 900);
  const [notifAbierto, setNotifAbierto] = useState(false);
  const [perfilAbierto, setPerfilAbierto] = useState(false);
  const [temaAbierto, setTemaAbierto] = useState(false);
  const [tema, setTema] = useState<Tema>(temaGuardado);
  const [cola, setCola] = useState<Pendiente[]>([]);
  const [colaAbierta, setColaAbierta] = useState(false);
  const refNotif = useRef<any>(null);
  const refPerfil = useRef<any>(null);
  const notifs = useDatos<any[]>(notifAbierto ? '/notificaciones' : null, [notifAbierto]);
  const [noLeidas, setNoLeidas] = useState(usuario?.notificaciones_no_leidas ?? 0);

  useEffect(() => {
    const f = () => void pendientes().then((l) => setCola(l.filter((p) => !p.usuario || p.usuario === usuario?.username)));
    f();
    window.addEventListener('bandeja-cambio', f);
    return () => window.removeEventListener('bandeja-cambio', f);
  }, [usuario?.username]);

  useEffect(() => {
    const t = setInterval(async () => {
      if (!navigator.onLine) return;
      try {
        const r = await fetch('/api/notificaciones?solo_no_leidas=true', { credentials: 'same-origin' });
        if (r.ok) setNoLeidas((await r.json()).length);
      } catch {
        /* sin conexión */
      }
    }, 60000);
    return () => clearInterval(t);
  }, []);

  const visibles = MENU.filter((m) => !m.permisos.length || tiene(...m.permisos))
    .map((m) => ({ ...m, hijos: m.hijos?.filter((h) => tiene(...h.permisos)) }));

  const seleccionado = (ruta?: string) => !!ruta && (ruta === '/' ? loc.pathname === '/' : loc.pathname === ruta);

  return (
    <NavigationLayout
      mode={colapsado ? 'Collapsed' : 'Expanded'}
      header={
        <ShellBar
          primaryTitle="Gestión Técnica"
          secondaryTitle={`CNEL EP — ${usuario?.unidad ?? 'UN Milagro'}`}
          logo={<img src="/icono.svg" alt="Inicio" />}
          showNotifications
          notificationsCount={noLeidas ? String(noLeidas) : undefined}
          onLogoClick={() => nav('/')}
          onNotificationsClick={(e: any) => {
            e.preventDefault();
            refNotif.current = e.detail.targetRef;
            setNotifAbierto(true);
          }}
          onProfileClick={(e: any) => {
            refPerfil.current = e.detail.targetRef;
            setPerfilAbierto(true);
          }}
          profile={<Avatar initials={(usuario?.nombre ?? '?').split(' ').map((x) => x[0]).slice(0, 2).join('')} />}
          startButton={<Button icon="menu2" design="Transparent" tooltip="Menú" onClick={() => setColapsado(!colapsado)} />}
        >
          {(cola.length > 0 || !enLinea) && (
            <ShellBarItem icon={enLinea ? 'upload-to-cloud' : 'disconnected'} text="Pendientes de envío"
              count={cola.length ? String(cola.length) : undefined} onClick={() => setColaAbierta(true)} />
          )}
        </ShellBar>
      }
      sideContent={
        <SideNavigation
          onSelectionChange={(e: any) => {
            const r = e.detail.item.dataset.ruta;
            if (r) {
              nav(r);
              if (window.innerWidth < 900) setColapsado(true);
            }
          }}
        >
          {visibles.map((m) => m.hijos ? (
            <SideNavigationItem key={m.texto} text={m.texto} icon={m.icono} expanded={m.hijos.some((h) => seleccionado(h.ruta))} unselectable>
              {m.hijos.map((h) => (
                <SideNavigationSubItem key={h.ruta} text={h.texto} data-ruta={h.ruta} selected={seleccionado(h.ruta)} />
              ))}
            </SideNavigationItem>
          ) : (
            <SideNavigationItem key={m.texto} text={m.texto} icon={m.icono} data-ruta={m.ruta} selected={seleccionado(m.ruta)} />
          ))}
        </SideNavigation>
      }
    >
      <main className="contenido">
        {!enLinea && (
          <MessageStrip design="Critical" hideCloseButton style={{ marginBottom: '0.75rem' }}>
            Sin conexión. Los formularios de campo se guardan en el dispositivo y se envían al recuperar la señal.
          </MessageStrip>
        )}
        {children}
      </main>

      <Popover open={notifAbierto} opener={refNotif.current} onClose={() => setNotifAbierto(false)} placement="Bottom"
        headerText="Notificaciones" style={{ maxWidth: 420 }}>
        <NotificationList>
          {(notifs.datos ?? []).slice(0, 30).map((n) => (
            <NotificationListItem key={n.id} titleText={n.titulo} read={n.leida}
              state={n.severidad === 'ERROR' ? 'Negative' : n.severidad === 'ADVERTENCIA' ? 'Critical' : 'None'}
              footnotes={<span>{fechaHora(n.creada_en)}</span>}
              onClick={async () => {
                await post(`/notificaciones/${n.id}/leida`);
                setNotifAbierto(false);
                setNoLeidas((x) => Math.max(0, x - (n.leida ? 0 : 1)));
                if (n.enlace) nav(n.enlace);
              }}>
              {n.mensaje}
            </NotificationListItem>
          ))}
        </NotificationList>
        <Button design="Transparent" onClick={async () => { await post('/notificaciones/leidas'); setNoLeidas(0); setNotifAbierto(false); }}>
          Marcar todas como leídas
        </Button>
      </Popover>

      <Popover open={perfilAbierto} opener={refPerfil.current} onClose={() => setPerfilAbierto(false)} placement="Bottom">
        <List headerText={usuario?.nombre}>
          <ListItemStandard description={usuario?.roles.join(', ')}>{usuario?.username}</ListItemStandard>
          <ListItemStandard icon="palette" onClick={() => { setPerfilAbierto(false); setTemaAbierto(true); }}>Tema: {TEMAS[tema]}</ListItemStandard>
          <ListItemStandard icon="log" onClick={() => void salir()}>Cerrar sesión</ListItemStandard>
        </List>
      </Popover>

      <Popover open={temaAbierto} opener={refPerfil.current} onClose={() => setTemaAbierto(false)} placement="Bottom" headerText="Tema de la aplicación">
        <List selectionMode="Single" onSelectionChange={(e: any) => {
          const t = e.detail.selectedItems[0]?.dataset.tema as Tema;
          if (t) { aplicarTema(t); setTema(t); setTemaAbierto(false); }
        }}>
          {(Object.keys(TEMAS) as Tema[]).map((t) => <ListItemStandard key={t} data-tema={t} selected={t === tema}>{TEMAS[t]}</ListItemStandard>)}
        </List>
      </Popover>

      <Popover open={colaAbierta} opener={refPerfil.current} onClose={() => setColaAbierta(false)} headerText="Pendientes de envío">
        <List noDataText="No hay registros pendientes">
          {cola.map((p) => (
            <ListItemStandard key={p.id} description={p.error ? `Error: ${p.error}` : `Guardado ${fechaHora(p.creado)}`}
              additionalText={p.intentos ? `${p.intentos} intento(s)` : ''}>
              {p.descripcion}
            </ListItemStandard>
          ))}
        </List>
        <Button design="Emphasized" disabled={!enLinea} onClick={() => void sincronizar()}>Enviar ahora</Button>
        {cola.some((p) => p.intentos > 2) && (
          <Button design="Negative" onClick={async () => { for (const p of cola.filter((x) => x.intentos > 2)) await descartar(p.id); }}>
            Descartar los que fallan
          </Button>
        )}
      </Popover>
    </NavigationLayout>
  );
}
