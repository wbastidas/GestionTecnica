// Usuarios, roles y ámbito de datos. La contraseña y el 2FA se administran en Keycloak.
import {
  Bar, Button, CheckBox, Dialog, DynamicPage, DynamicPageTitle, Input, Label, MessageStrip, MultiComboBox, MultiComboBoxItem,
  Option, Select, Tag, Title,
} from '@ui5/webcomponents-react';
import { useState } from 'react';
import { MensajeError, Seccion, Tabla, useAviso } from '../../componentes/Comunes';
import { post, put, qs } from '../../lib/api';
import { fechaHora } from '../../lib/formato';
import { useDatos } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

type Ambito = { nivel: string; ref_id: number | null };
const NIVELES: Record<string, string> = { UN: 'Toda la unidad de negocio', ZONA: 'Zona', SUBESTACION: 'Subestación', ALIMENTADOR: 'Alimentador' };
const RUTA_NIVEL: Record<string, string> = { ZONA: '/red/zonas', SUBESTACION: '/red/subestaciones', ALIMENTADOR: '/red/alimentadores' };

function EditorAmbito({ valor, alCambiar, alQuitar }: { valor: Ambito; alCambiar: (a: Ambito) => void; alQuitar: () => void }) {
  const refs = useDatos<any[]>(RUTA_NIVEL[valor.nivel] ?? null);
  return (
    <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 6 }}>
      <Select onChange={(e: any) => alCambiar({ nivel: e.detail.selectedOption.value, ref_id: null })} style={{ width: '14rem' }}>
        {Object.entries(NIVELES).map(([k, v]) => <Option key={k} value={k} selected={valor.nivel === k}>{v}</Option>)}
      </Select>
      {valor.nivel !== 'UN' && (
        <Select onChange={(e: any) => alCambiar({ ...valor, ref_id: Number(e.detail.selectedOption.value) })} style={{ width: '16rem' }}>
          <Option value="">Seleccione…</Option>
          {(refs.datos ?? []).map((r) => <Option key={r.id} value={String(r.id)} selected={valor.ref_id === r.id}>{r.codigo} — {r.nombre}</Option>)}
        </Select>
      )}
      <Button design="Transparent" icon="delete" tooltip="Quitar" onClick={alQuitar} />
    </div>
  );
}

export default function Usuarios() {
  const aviso = useAviso();
  const { usuario: yo, tiene } = useSesion();
  const [q, setQ] = useState('');
  const [rol, setRol] = useState('');
  const { datos, error, cargando, recargar } = useDatos<any>('/admin/usuarios' + qs({ q, rol }));
  const roles = useDatos<any>('/admin/roles');
  const personas = useDatos<any[]>(tiene('admin.usuarios') ? '/personas' : null);
  const [ed, setEd] = useState<any>(null);
  const [err, setErr] = useState<Error | null>(null);
  const lista: any[] = roles.datos?.roles ?? [];
  const editable = tiene('admin.usuarios');

  const guardar = async () => {
    setErr(null);
    const cuerpo = { username: ed.username, nombre: ed.nombre, email: ed.email || null, roles: ed.roles, ambitos: ed.ambitos,
      persona_id: ed.persona_id || null, jefe_id: ed.jefe_id || null, activo: ed.activo };
    try {
      if (ed.id) await put(`/admin/usuarios/${ed.id}`, cuerpo); else await post('/admin/usuarios', cuerpo);
      aviso('Usuario guardado'); setEd(null); void recargar();
    } catch (e) { setErr(e as Error); }
  };

  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Usuarios y roles</Title>}
      subheading={<span>El acceso se autentica en Keycloak con segundo factor obligatorio; aquí se asignan roles y ámbito.</span>}
      actionsBar={editable ? <Button design="Emphasized" icon="add-employee" onClick={() => setEd({ username: '', nombre: '', email: '', roles: [], ambitos: [{ nivel: 'UN', ref_id: null }], activo: true })}>Nuevo usuario</Button> : undefined} />}>
      <div className="barra-filtros">
        <div className="campo"><Label>Buscar</Label><Input showClearIcon value={q} onChange={(e: any) => setQ(e.target.value)} placeholder="Usuario o nombre" /></div>
        <div className="campo"><Label>Rol</Label>
          <Select onChange={(e: any) => setRol(e.detail.selectedOption.value)}>
            <Option value="">Todos</Option>
            {lista.map((r) => <Option key={r.codigo} value={r.codigo}>{r.nombre}</Option>)}
          </Select></div>
      </div>
      <MensajeError error={error} />
      <Tabla cargando={cargando} datos={datos?.items} filas={15} alClic={editable ? (u) => { setErr(null); setEd({ ...u, jefe_id: u.jefe_id ?? '', persona_id: u.persona_id ?? '' }); } : undefined} columnas={[
        { Header: 'Usuario', accessor: 'username' },
        { Header: 'Nombre', accessor: 'nombre', minWidth: 200 },
        { Header: 'Roles', accessor: 'roles', minWidth: 260, Cell: ({ value }) => <span style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>{value.map((r: string) => <Tag key={r}>{r}</Tag>)}</span> },
        { Header: 'Ámbito', accessor: 'ambitos', Cell: ({ value }) => value.map((a: Ambito) => a.nivel === 'UN' ? 'UN' : `${a.nivel} ${a.ref_id}`).join(', ') },
        { Header: 'Jefe', accessor: 'jefe' },
        { Header: 'Activo', accessor: 'activo', width: 70, Cell: ({ value }) => (value ? 'Sí' : 'No') },
        { Header: 'Alta', accessor: 'creado_en', Cell: ({ value }) => fechaHora(value) },
      ]} />
      <Seccion titulo="Roles y permisos">
        <Tabla filas={lista.length || 5} datos={lista} columnas={[
          { Header: 'Rol', accessor: 'nombre', width: 220 },
          { Header: 'Permisos', accessor: 'permisos', Cell: ({ value }) => <span style={{ whiteSpace: 'normal', fontSize: '0.75rem' }}>{value.join(' · ')}</span> },
        ]} />
      </Seccion>
      <Dialog open={!!ed} headerText={ed?.id ? `Editar ${ed.username}` : 'Nuevo usuario'} onClose={() => setEd(null)} style={{ width: 'min(46rem, 96vw)' }}
        footer={<Bar design="Footer" endContent={<><Button design="Emphasized" onClick={() => void guardar()}>Guardar</Button><Button design="Transparent" onClick={() => setEd(null)}>Cancelar</Button></>} />}>
        {ed && (
          <>
            {ed.id === yo?.id && <MessageStrip design="Critical" hideCloseButton>Segregación de funciones: no puede cambiar sus propios roles ni ámbito; otro administrador debe hacerlo.</MessageStrip>}
            <div className="formulario">
              <div className="campo"><Label required>Usuario (igual que en Keycloak)</Label><Input disabled={!!ed.id} value={ed.username} onInput={(e: any) => setEd({ ...ed, username: e.target.value.toLowerCase() })} /></div>
              <div className="campo"><Label required>Nombre</Label><Input value={ed.nombre} onInput={(e: any) => setEd({ ...ed, nombre: e.target.value })} /></div>
              <div className="campo"><Label>Correo</Label><Input type="Email" value={ed.email ?? ''} onInput={(e: any) => setEd({ ...ed, email: e.target.value })} /></div>
              <div className="campo"><Label>Persona (personal técnico)</Label>
                <Select onChange={(e: any) => setEd({ ...ed, persona_id: Number(e.detail.selectedOption.value) || '' })}>
                  <Option value="">Sin vincular</Option>
                  {(personas.datos ?? []).map((p) => <Option key={p.id} value={String(p.id)} selected={ed.persona_id === p.id}>{p.nombres} — {p.cargo}</Option>)}
                </Select></div>
              <div className="campo"><Label>Jefe inmediato</Label>
                <Select onChange={(e: any) => setEd({ ...ed, jefe_id: Number(e.detail.selectedOption.value) || '' })}>
                  <Option value="">Ninguno</Option>
                  {(datos?.items ?? []).filter((u: any) => u.id !== ed.id).map((u: any) => <Option key={u.id} value={String(u.id)} selected={ed.jefe_id === u.id}>{u.nombre}</Option>)}
                </Select></div>
              <div className="campo"><Label>Estado</Label><CheckBox text="Activo" checked={ed.activo} onChange={(e: any) => setEd({ ...ed, activo: e.target.checked })} /></div>
              <div className="campo ancho"><Label required>Roles</Label>
                <MultiComboBox onSelectionChange={(e: any) => setEd({ ...ed, roles: e.detail.items.map((i: any) => i.dataset.codigo) })}>
                  {lista.map((r) => <MultiComboBoxItem key={r.codigo} data-codigo={r.codigo} text={r.nombre} selected={ed.roles.includes(r.codigo)} />)}
                </MultiComboBox></div>
              <div className="campo ancho"><Label required>Ámbito de datos</Label>
                {ed.ambitos.map((a: Ambito, i: number) => (
                  <EditorAmbito key={i} valor={a} alCambiar={(n) => setEd({ ...ed, ambitos: ed.ambitos.map((x: Ambito, j: number) => (j === i ? n : x)) })}
                    alQuitar={() => setEd({ ...ed, ambitos: ed.ambitos.filter((_: Ambito, j: number) => j !== i) })} />
                ))}
                <Button design="Transparent" icon="add" onClick={() => setEd({ ...ed, ambitos: [...ed.ambitos, { nivel: 'ZONA', ref_id: null }] })}>Agregar ámbito</Button>
              </div>
            </div>
            <MensajeError error={err} />
          </>
        )}
      </Dialog>
    </DynamicPage>
  );
}
