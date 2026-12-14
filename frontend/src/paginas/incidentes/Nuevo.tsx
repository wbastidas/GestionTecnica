// Formulario de guardias: reporte estructurado de incidentes, con GPS y fotos. Funciona sin conexión.
import { Button, DynamicPage, DynamicPageTitle, Input, Label, List, ListItemStandard, MessageStrip, Option, Select, TextArea, Title } from '@ui5/webcomponents-react';
import { useState } from 'react';
import { MensajeError, Prioridad, Seccion, useAviso } from '../../componentes/Comunes';
import Fotos, { type FotoTomada } from '../../componentes/Fotos';
import { ErrorApi, esTransitorio, post } from '../../lib/api';
import { encolar } from '../../lib/bandeja';
import { fechaHora, uuid } from '../../lib/formato';
import { obtenerGps, useDatos, useEnLinea } from '../../lib/hooks';

const VACIO = { tipo: '', descripcion: '', direccion: '', referencia: '', ciudad: 'Milagro', codigo_unico: '', nombre: '', telefono: '' };

export default function Nuevo() {
  const aviso = useAviso();
  const enLinea = useEnLinea();
  const tipos = useDatos<any[]>('/incidentes/tipos');
  const mios = useDatos<any[]>('/incidentes/mis-reportes');
  const [f, setF] = useState({ ...VACIO });
  const [gps, setGps] = useState<{ lat: number; lon: number; precision: number } | null>(null);
  const [fotos, setFotos] = useState<FotoTomada[]>([]);
  const [error, setError] = useState<Error | null>(null);
  const [resultado, setResultado] = useState<any>(null);
  const [ocupado, setOcupado] = useState(false);
  const fijar = (k: keyof typeof VACIO) => (e: any) => setF({ ...f, [k]: e.target.value });

  const enviar = async () => {
    setError(null);
    setResultado(null);
    if (!f.tipo || f.descripcion.trim().length < 3) { setError(new Error('Indique el tipo y una descripción')); return; }
    if (f.telefono && !/^0?9\d{8}$/.test(f.telefono)) { setError(new Error('Teléfono celular no válido (09xxxxxxxx)')); return; }
    if (f.codigo_unico && !/^\d{6,13}$/.test(f.codigo_unico)) { setError(new Error('El código único es numérico (6 a 13 dígitos)')); return; }
    const cuerpo: any = { tipo: f.tipo, descripcion: f.descripcion.trim(), fecha: new Date().toISOString() };
    for (const k of ['direccion', 'referencia', 'ciudad', 'codigo_unico', 'nombre', 'telefono'] as const) if (f[k].trim()) cuerpo[k] = f[k].trim();
    if (gps) { cuerpo.lat = gps.lat; cuerpo.lon = gps.lon; }
    cuerpo.fotos = fotos.map((x) => x.archivo_id ?? `foto:${x.archivo_clave}`);
    const pendientesFoto = fotos.filter((x) => x.archivo_clave);
    const guardarLocal = async () => {
      await encolar({ id: uuid(), tipo: 'INCIDENTE', descripcion: `Incidente ${f.tipo} — ${f.direccion || f.descripcion.slice(0, 40)}`,
        ruta: '/incidentes/formulario', cuerpo,
        fotos: pendientesFoto.map((x) => ({ clave: x.archivo_clave!, campo: 'fotos', tipo: x.tipo, lat: x.lat, lon: x.lon, precision: x.precision })) });
      aviso('Sin conexión o servidor ocupado: el reporte quedó en la bandeja de salida y se enviará solo');
      setF({ ...VACIO }); setFotos([]); setGps(null);
    };
    setOcupado(true);
    try {
      if (!enLinea || pendientesFoto.length) { await guardarLocal(); return; }
      const r = await post('/incidentes/formulario', cuerpo);
      setResultado(r.incidente);
      aviso(r.incidente?.nuevo === false ? `Se sumó al incidente ${r.incidente.codigo}` : 'Reporte enviado');
      setF({ ...VACIO }); setFotos([]); setGps(null);
      void mios.recargar();
    } catch (e) {
      if (esTransitorio(e)) await guardarLocal();
      else setError(e as Error);
    } finally {
      setOcupado(false);
    }
  };

  return (
    <DynamicPage titleArea={<DynamicPageTitle heading={<Title>Reportar incidente</Title>}
      subheading={<span>Formulario de guardias {enLinea ? '' : '· SIN CONEXIÓN (se guardará en el teléfono)'}</span>} />}>
      {resultado && (
        <MessageStrip design="Positive" style={{ marginBottom: 8 }} onClose={() => setResultado(null)}>
          {resultado.nuevo ? 'Incidente creado' : 'Reporte agregado al incidente existente'} <b>{resultado.codigo}</b> — prioridad <Prioridad valor={resultado.prioridad} />
        </MessageStrip>
      )}
      <Seccion titulo="Datos del incidente">
        <div className="formulario">
          <div className="campo"><Label required>Tipo</Label>
            <Select onChange={(e: any) => setF({ ...f, tipo: e.detail.selectedOption.value })}>
              <Option value="" selected={!f.tipo}>Seleccione…</Option>
              {(tipos.datos ?? []).map((t) => <Option key={t.codigo} value={t.codigo} selected={f.tipo === t.codigo}>{t.nombre}</Option>)}
            </Select></div>
          <div className="campo"><Label>Ciudad / parroquia</Label><Input value={f.ciudad} onInput={fijar('ciudad')} /></div>
          <div className="campo ancho"><Label required>Descripción</Label><TextArea rows={3} value={f.descripcion} onInput={fijar('descripcion')} placeholder="Qué pasa, desde cuándo, si hay riesgo para personas…" /></div>
          <div className="campo"><Label>Dirección</Label><Input value={f.direccion} onInput={fijar('direccion')} /></div>
          <div className="campo"><Label>Referencia</Label><Input value={f.referencia} onInput={fijar('referencia')} /></div>
          <div className="campo"><Label>Código único (planilla)</Label><Input value={f.codigo_unico} onInput={fijar('codigo_unico')} /></div>
          <div className="campo"><Label>Nombre de quien reporta</Label><Input value={f.nombre} onInput={fijar('nombre')} /></div>
          <div className="campo"><Label>Teléfono</Label><Input type="Tel" value={f.telefono} onInput={fijar('telefono')} placeholder="09xxxxxxxx" /></div>
          <div className="campo"><Label>Ubicación</Label>
            <Button icon="map" onClick={async () => { try { setGps(await obtenerGps()); } catch (e) { setError(e as Error); } }}>
              {gps ? `GPS ±${Math.round(gps.precision)} m` : 'Tomar ubicación GPS'}</Button></div>
        </div>
      </Seccion>
      <Seccion titulo="Fotos">
        <Fotos valor={fotos} alCambiar={setFotos} tipos={['OTRA']} bucket="incidentes-media" permitirSinConexion />
      </Seccion>
      <MensajeError error={error} />
      <Button design="Emphasized" icon="paper-plane" disabled={ocupado} onClick={() => void enviar()} style={{ margin: '0.5rem 0 1rem' }}>
        {ocupado ? 'Enviando…' : 'Enviar reporte'}</Button>
      <Seccion titulo="Mis reportes recientes">
        <List>
          {(mios.datos ?? []).map((m, i) => (
            <ListItemStandard key={i} description={m.texto.split('\n').slice(0, 2).join(' · ').replace(/\*/g, '')} additionalText={m.estado ?? ''}>
              {fechaHora(m.fecha)} {m.incidente ? `— ${m.incidente}` : ''}
            </ListItemStandard>
          ))}
        </List>
      </Seccion>
    </DynamicPage>
  );
}
