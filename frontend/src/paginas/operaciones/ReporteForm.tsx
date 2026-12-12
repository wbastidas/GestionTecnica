// Reporte diario de la cuadrilla (formulario móvil). Funciona sin conexión: el borrador se guarda en el dispositivo
// y el envío queda en la bandeja de salida con su client_uuid hasta recuperar la señal.
import {
  Bar, Button, CheckBox, DynamicPage, DynamicPageTitle, Input, Label, MessageStrip, Option, Panel, Select, StepInput,
  TextArea, Title,
} from '@ui5/webcomponents-react';
import { useEffect, useMemo, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { MensajeError, Seccion, useAviso } from '../../componentes/Comunes';
import BotonEscaner from '../../componentes/Escaner';
import Firma from '../../componentes/Firma';
import Fotos, { aRefs, type FotoTomada } from '../../componentes/Fotos';
import { api, get, post, put, ErrorApi } from '../../lib/api';
import { borrarBorrador, encolar, guardarBorrador, guardarFoto, leerBorrador } from '../../lib/bandeja';
import { aLocalInput, deLocalInput, hoyLocal, uuid } from '../../lib/formato';
import { obtenerGps, useDatos, useEnLinea } from '../../lib/hooks';
import { useSesion } from '../../lib/sesion';

interface Material { material_codigo: string; tipo: 'NUEVO' | 'RETIRADO' | 'REUTILIZADO'; cantidad: number; transformador_serie?: string }
interface Actividad {
  clave: string;
  ot_id?: number;
  actividad_codigo: string;
  detalle: string;
  hora_inicio: string;
  hora_fin: string;
  direccion: string;
  tramite: string;
  poste_codigo: string;
  lat?: number;
  lon?: number;
  gps_precision_m?: number;
  materiales: Material[];
  fotos: FotoTomada[];
  transformador_instalado_serie: string;
  transformador_retirado_serie: string;
  estructura_codigo: string;
  declarar_banco: boolean;
  fusible_tipo: string;
  fusible_amperaje: string;
  pararrayos: boolean;
  tension_a: string;
  tension_b: string;
  tension_c: string;
  resistencia_tierra: string;
  fotos_evento: FotoTomada[];
  fotos_retiro: FotoTomada[];
}

interface Formulario {
  client_uuid: string;
  fecha: string;
  jefe_guardia_id?: number;
  liniero1_id?: number;
  liniero2_id?: number;
  hora_inicio: string;
  hora_fin: string;
  firma_archivo_id?: number;
  actividades: Actividad[];
}

const nuevaActividad = (): Actividad => ({
  clave: uuid(), actividad_codigo: '', detalle: '', hora_inicio: aLocalInput(), hora_fin: '', direccion: '', tramite: '',
  poste_codigo: '', materiales: [], fotos: [], transformador_instalado_serie: '', transformador_retirado_serie: '',
  estructura_codigo: '', declarar_banco: false, fusible_tipo: '', fusible_amperaje: '', pararrayos: false, tension_a: '',
  tension_b: '', tension_c: '', resistencia_tierra: '', fotos_evento: [], fotos_retiro: [],
});

const num = (v: string) => (v === '' || v === undefined ? undefined : Number(v));
const sinVacios = (o: Record<string, any>) => {
  const r = Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined && v !== '' && v !== null));
  return Object.keys(r).length ? r : undefined;
};

function aCuerpo(f: Formulario, cuadrilla_id: number) {
  return {
    client_uuid: f.client_uuid, fecha: f.fecha, cuadrilla_id, jefe_guardia_id: f.jefe_guardia_id,
    liniero1_id: f.liniero1_id || undefined, liniero2_id: f.liniero2_id || undefined,
    hora_inicio: f.hora_inicio ? deLocalInput(f.hora_inicio) : undefined, hora_fin: f.hora_fin ? deLocalInput(f.hora_fin) : undefined,
    firma_archivo_id: f.firma_archivo_id,
    actividades: f.actividades.map((a) => ({
      ot_id: a.ot_id || undefined, actividad_codigo: a.actividad_codigo, detalle: a.detalle || undefined,
      hora_inicio: deLocalInput(a.hora_inicio), hora_fin: a.hora_fin ? deLocalInput(a.hora_fin) : undefined,
      direccion: a.direccion || undefined, tramite: a.tramite || undefined, poste_codigo: a.poste_codigo || undefined,
      lat: a.lat, lon: a.lon, gps_precision_m: a.gps_precision_m,
      materiales: a.materiales.filter((m) => m.material_codigo && m.cantidad > 0).map((m) => ({ ...m, transformador_serie: m.transformador_serie || undefined })),
      fotos: a.fotos.map((x) => x.archivo_id ?? 'foto:' + x.archivo_clave),
      transformador_instalado_serie: a.transformador_instalado_serie || undefined,
      transformador_retirado_serie: a.transformador_retirado_serie || undefined,
      estructura_codigo: a.estructura_codigo || undefined, declarar_banco: a.declarar_banco,
      protecciones: sinVacios({ fusible_tipo: a.fusible_tipo, fusible_amperaje: num(a.fusible_amperaje), pararrayos: a.pararrayos || undefined }),
      mediciones: sinVacios({
        tension_v: sinVacios({ A: num(a.tension_a), B: num(a.tension_b), C: num(a.tension_c) }),
        resistencia_tierra_ohm: num(a.resistencia_tierra),
      }),
      fotos_evento: aRefs(a.fotos_evento), fotos_retiro: aRefs(a.fotos_retiro),
    })),
  };
}

function desdeServidor(r: any): Formulario {
  const loc = (v?: string) => (v ? aLocalInput(new Date(v)) : '');
  return {
    client_uuid: r.client_uuid ?? uuid(), fecha: r.fecha, jefe_guardia_id: r.jefe_guardia_id, firma_archivo_id: r.firma_archivo_id ?? undefined, liniero1_id: r.liniero1_id ?? undefined,
    liniero2_id: r.liniero2_id ?? undefined, hora_inicio: loc(r.hora_inicio), hora_fin: loc(r.hora_fin),
    actividades: r.actividades.map((a: any) => {
      const de = a.datos_evento ?? {};
      const fotoSrv = (l: any[]) => (l ?? []).map((x: any) => ({ tipo: x.tipo, archivo_id: x.archivo_id, vista: `/icono.svg` }));
      return {
        ...nuevaActividad(), ot_id: a.ot_id ?? undefined, actividad_codigo: a.actividad.codigo, detalle: a.detalle ?? '',
        hora_inicio: loc(a.hora_inicio), hora_fin: loc(a.hora_fin), direccion: a.direccion ?? '', tramite: a.tramite ?? '',
        poste_codigo: a.poste_codigo ?? '', lat: a.lat ?? undefined, lon: a.lon ?? undefined, gps_precision_m: a.gps_precision_m ?? undefined,
        materiales: a.materiales.map((m: any) => ({ material_codigo: m.material_codigo, tipo: m.tipo, cantidad: m.cantidad, transformador_serie: m.transformador_serie ?? '' })),
        fotos: (a.fotos ?? []).map((id: number) => ({ tipo: 'OTRA', archivo_id: id, vista: '/icono.svg' })),
        transformador_instalado_serie: a.transformador_instalado_serie ?? '', transformador_retirado_serie: a.transformador_retirado_serie ?? '',
        estructura_codigo: a.estructura_codigo ?? '', declarar_banco: !!de.declarar_banco,
        fusible_tipo: de.protecciones?.fusible_tipo ?? '', fusible_amperaje: String(de.protecciones?.fusible_amperaje ?? ''),
        pararrayos: !!de.protecciones?.pararrayos, tension_a: String(de.mediciones?.tension_v?.A ?? ''), tension_b: String(de.mediciones?.tension_v?.B ?? ''),
        tension_c: String(de.mediciones?.tension_v?.C ?? ''), resistencia_tierra: String(de.mediciones?.resistencia_tierra_ohm ?? ''),
        fotos_evento: fotoSrv(de.fotos_evento), fotos_retiro: fotoSrv(de.fotos_retiro),
      };
    }),
  };
}

function EditorActividad({ a, i, cambiar, quitar, catalogos, ots }: {
  a: Actividad; i: number; cambiar: (a: Actividad) => void; quitar: () => void;
  catalogos: { actividades: any[]; materiales: any[]; estructuras: any[]; inventario: any[] }; ots: any[];
}) {
  const [gpsError, setGpsError] = useState('');
  const act = catalogos.actividades.find((x) => x.codigo === a.actividad_codigo);
  const evento = act?.evento_transformador as string | undefined;
  const set = (k: keyof Actividad) => (e: any) => cambiar({ ...a, [k]: e.target.value });
  const ubicar = async () => {
    setGpsError('');
    try {
      const g = await obtenerGps();
      const n = { ...a, lat: g.lat, lon: g.lon, gps_precision_m: Math.round(g.precision) };
      if (!a.poste_codigo && navigator.onLine) {
        const postes = await get<any[]>(`/red/postes?lat=${g.lat}&lon=${g.lon}&radio_m=80`).catch(() => []);
        if (postes[0]) {
          n.poste_codigo = postes[0].codigo;
          n.direccion ||= [postes[0].direccion, postes[0].sector].filter(Boolean).join(', ');
        }
      }
      cambiar(n);
    } catch (e: any) {
      setGpsError(e.message);
    }
  };
  // Poste escrito o escaneado: se busca en la copia local del SIG y se sugiere la dirección (sin señal, queda el código)
  const completarPoste = async (codigo: string) => {
    const base = { ...a, poste_codigo: codigo.trim() };
    cambiar(base);
    if (!base.poste_codigo || base.direccion || !navigator.onLine) return;
    const postes = await get<any[]>(`/red/postes?q=${encodeURIComponent(base.poste_codigo)}`).catch(() => []);
    const p = postes.find((x) => x.codigo === base.poste_codigo || x.codigo_sig === base.poste_codigo);
    if (p) cambiar({ ...base, direccion: [p.direccion, p.sector].filter(Boolean).join(', ') });
  };
  const elegirOt = (id: string) => {
    const o = ots.find((x) => String(x.id) === id);
    cambiar({ ...a, ot_id: o?.id, direccion: a.direccion || o?.direccion || '', poste_codigo: a.poste_codigo || o?.poste_codigo || '', tramite: a.tramite || o?.id_origen || '' });
  };
  return (
    <Panel headerText={`Actividad ${i + 1}${act ? ': ' + act.descripcion : ''}`} collapsed={false} fixed={false}>
      <div className="formulario">
        <div className="campo"><Label>Orden de trabajo</Label>
          <Select onChange={(e: any) => elegirOt(e.detail.selectedOption.value)}>
            <Option value="">— Sin OT —</Option>
            {ots.map((o) => <Option key={o.id} value={String(o.id)} selected={o.id === a.ot_id}>{o.id_origen} · {o.descripcion?.slice(0, 40)}</Option>)}
          </Select></div>
        <div className="campo"><Label required>Actividad</Label>
          <Select onChange={(e: any) => cambiar({ ...a, actividad_codigo: e.detail.selectedOption.value })}>
            <Option value="">— Seleccione —</Option>
            {catalogos.actividades.map((x) => <Option key={x.codigo} value={x.codigo} selected={x.codigo === a.actividad_codigo}>{x.descripcion}</Option>)}
          </Select></div>
        <div className="campo"><Label required>Hora de inicio</Label><Input value={a.hora_inicio} onInput={set('hora_inicio')} placeholder="AAAA-MM-DDTHH:MM" /></div>
        <div className="campo"><Label>Hora de fin</Label>
          <div style={{ display: 'flex', gap: 4 }}><Input value={a.hora_fin} onInput={set('hora_fin')} placeholder="AAAA-MM-DDTHH:MM" style={{ flex: 1 }} />
            <Button icon="present" tooltip="Ahora" onClick={() => cambiar({ ...a, hora_fin: aLocalInput() })} /></div></div>
        <div className="campo"><Label required={!!evento}>Poste (código SIG)</Label>
          <div style={{ display: 'flex', gap: 4 }}><Input value={a.poste_codigo} onInput={set('poste_codigo')} onChange={(e: any) => completarPoste(e.target.value)} style={{ flex: 1 }} />
            <BotonEscaner alLeer={completarPoste} /></div></div>
        <div className="campo"><Label>Ubicación GPS</Label>
          <Button icon="locate-me" onClick={ubicar}>{a.lat ? `${a.lat.toFixed(5)}, ${a.lon!.toFixed(5)} (±${a.gps_precision_m} m)` : 'Tomar ubicación'}</Button>
          {gpsError && <span style={{ color: 'var(--sapNegativeTextColor)' }}>{gpsError}</span>}</div>
        <div className="campo"><Label>Dirección</Label><Input value={a.direccion} onInput={set('direccion')} /></div>
        <div className="campo"><Label>Trámite / N.º de reclamo</Label><Input value={a.tramite} onInput={set('tramite')} /></div>
        <div className="campo ancho"><Label>Detalle del trabajo</Label><TextArea rows={2} value={a.detalle} onInput={set('detalle')} /></div>
      </div>

      {evento && (
        <Seccion titulo={evento === 'CAMBIO' ? 'Cambio de transformador' : evento === 'INSTALACION' ? 'Instalación de transformador' : 'Retiro de transformador'}>
          <div className="formulario">
            {(evento === 'RETIRO' || evento === 'CAMBIO') && (
              <div className="campo"><Label required>Serie del transformador retirado</Label><Input value={a.transformador_retirado_serie} onInput={set('transformador_retirado_serie')} /></div>
            )}
            {(evento === 'INSTALACION' || evento === 'CAMBIO') && (
              <>
                <div className="campo"><Label required>Transformador instalado (reservado para la cuadrilla)</Label>
                  <Select onChange={(e: any) => cambiar({ ...a, transformador_instalado_serie: e.detail.selectedOption.value })}>
                    <Option value="">— Seleccione —</Option>
                    {catalogos.inventario.map((t) => <Option key={t.serie} value={t.serie} selected={t.serie === a.transformador_instalado_serie}>
                      {t.serie} · {t.potencia_kva} kVA · {t.fases}F · {t.estado.toLowerCase()}</Option>)}
                  </Select></div>
                <div className="campo"><Label required>Estructura (catálogo CNEL)</Label>
                  <Select onChange={(e: any) => cambiar({ ...a, estructura_codigo: e.detail.selectedOption.value })}>
                    <Option value="">— Seleccione —</Option>
                    {catalogos.estructuras.map((x) => <Option key={x.codigo} value={x.codigo} selected={x.codigo === a.estructura_codigo}>{x.codigo} · {x.descripcion}</Option>)}
                  </Select></div>
                <div className="campo"><Label>Tirafusible (tipo)</Label><Input value={a.fusible_tipo} onInput={set('fusible_tipo')} placeholder="K, T, SF…" /></div>
                <div className="campo"><Label>Tirafusible (A)</Label><Input type="Number" value={a.fusible_amperaje} onInput={set('fusible_amperaje')} /></div>
                <CheckBox text="Instaló pararrayos" checked={a.pararrayos} onChange={(e: any) => cambiar({ ...a, pararrayos: e.target.checked })} />
                <CheckBox text="El punto es un banco de transformadores" checked={a.declarar_banco} onChange={(e: any) => cambiar({ ...a, declarar_banco: e.target.checked })} />
                <div className="campo"><Label>Tensión fase A (V)</Label><Input type="Number" value={a.tension_a} onInput={set('tension_a')} /></div>
                <div className="campo"><Label>Tensión fase B (V)</Label><Input type="Number" value={a.tension_b} onInput={set('tension_b')} /></div>
                <div className="campo"><Label>Tensión fase C (V)</Label><Input type="Number" value={a.tension_c} onInput={set('tension_c')} /></div>
                <div className="campo"><Label>Resistencia de puesta a tierra (Ω)</Label><Input type="Number" value={a.resistencia_tierra} onInput={set('resistencia_tierra')} /></div>
                <div className="campo ancho"><Label required>Fotos de la instalación: placa, estructura antes, después y puesta a tierra</Label>
                  <Fotos permitirSinConexion valor={a.fotos_evento} alCambiar={(f) => cambiar({ ...a, fotos_evento: f })}
                    tipos={['PLACA', 'ESTRUCTURA_ANTES', 'ESTRUCTURA_DESPUES', 'PUESTA_TIERRA', 'OTRA']} /></div>
              </>
            )}
            {(evento === 'RETIRO' || evento === 'CAMBIO') && (
              <div className="campo ancho"><Label required>Fotos del retiro: placa del retirado, estructura antes y después</Label>
                <Fotos permitirSinConexion valor={a.fotos_retiro} alCambiar={(f) => cambiar({ ...a, fotos_retiro: f })}
                  tipos={['PLACA', 'ESTRUCTURA_ANTES', 'ESTRUCTURA_DESPUES', 'OTRA']} /></div>
            )}
          </div>
        </Seccion>
      )}

      <Seccion titulo="Materiales" acciones={<Button icon="add" design="Transparent" onClick={() => cambiar({ ...a, materiales: [...a.materiales, { material_codigo: '', tipo: 'NUEVO', cantidad: 1 }] })}>Agregar</Button>}>
        {a.materiales.map((m, j) => {
          const mat = catalogos.materiales.find((x) => x.codigo === m.material_codigo);
          const cm = (p: Partial<Material>) => cambiar({ ...a, materiales: a.materiales.map((x, k) => (k === j ? { ...x, ...p } : x)) });
          return (
            <div key={j} className="formulario" style={{ alignItems: 'end', marginBottom: 6 }}>
              <div className="campo"><Label>Material</Label>
                <Select onChange={(e: any) => cm({ material_codigo: e.detail.selectedOption.value })}>
                  <Option value="">— Seleccione —</Option>
                  {catalogos.materiales.map((x) => <Option key={x.codigo} value={x.codigo} selected={x.codigo === m.material_codigo}>{x.descripcion}</Option>)}
                </Select></div>
              <div className="campo"><Label>Tipo</Label>
                <Select onChange={(e: any) => cm({ tipo: e.detail.selectedOption.value })}>
                  {['NUEVO', 'RETIRADO', 'REUTILIZADO'].map((t) => <Option key={t} value={t} selected={t === m.tipo}>{t.toLowerCase()}</Option>)}
                </Select></div>
              <div className="campo"><Label>Cantidad ({mat?.unidad ?? 'u'})</Label>
                <StepInput value={m.cantidad} min={0} step={mat?.unidad === 'm' ? 0.5 : 1} valuePrecision={mat?.unidad === 'm' ? 1 : 0} onChange={(e: any) => cm({ cantidad: Number(e.target.value) })} /></div>
              {mat?.es_transformador && <div className="campo"><Label required>Serie</Label><Input value={m.transformador_serie ?? ''} onInput={(e: any) => cm({ transformador_serie: e.target.value })} /></div>}
              <Button icon="delete" design="Transparent" tooltip="Quitar" onClick={() => cambiar({ ...a, materiales: a.materiales.filter((_, k) => k !== j) })} />
            </div>
          );
        })}
      </Seccion>
      <div className="campo"><Label>Otras fotos de la actividad</Label>
        <Fotos permitirSinConexion valor={a.fotos} alCambiar={(f) => cambiar({ ...a, fotos: f })} tipos={['OTRA']} /></div>
      <Button design="Negative" icon="delete" style={{ marginTop: 8 }} onClick={quitar}>Quitar actividad</Button>
    </Panel>
  );
}

export default function ReporteForm() {
  const { id } = useParams();
  const nav = useNavigate();
  const aviso = useAviso();
  const enLinea = useEnLinea();
  const { usuario } = useSesion();
  const mis = useDatos<any>('/mis-ot');
  const actividades = useDatos<any[]>('/catalogos/actividades');
  const materiales = useDatos<any[]>('/catalogos/materiales');
  const estructuras = useDatos<any[]>('/catalogos/estructuras');
  const inventario = useDatos<any[]>('/inventario/disponibles');
  const claveBorrador = `reporte:${id ?? 'nuevo'}:${usuario?.username}`;
  const [f, setF] = useState<Formulario | null>(null);
  const [error, setError] = useState<ErrorApi | Error | null>(null);
  const [validaciones, setValidaciones] = useState<string[]>([]);
  const [ocupado, setOcupado] = useState(false);
  const [firma, setFirma] = useState<Blob | null>(null);

  useEffect(() => {
    void (async () => {
      const b = await leerBorrador<Formulario>(claveBorrador);
      if (b) return setF(b);
      if (id) {
        const r = await get(`/reportes/${id}`);
        setValidaciones(r.validaciones ?? []);
        return setF(desdeServidor(r));
      }
      setF({ client_uuid: uuid(), fecha: hoyLocal(), hora_inicio: aLocalInput(), hora_fin: '', actividades: [nuevaActividad()],
             jefe_guardia_id: usuario?.persona_id ?? undefined });
    })().catch((e) => setError(e));
  }, [claveBorrador, id, usuario]);

  // Autoguardado local del borrador
  useEffect(() => {
    if (f) void guardarBorrador(claveBorrador, f);
  }, [f, claveBorrador]);

  const integrantes: any[] = mis.datos?.integrantes ?? [];
  const cuadrilla = mis.datos?.cuadrilla;
  const catalogos = useMemo(() => ({
    actividades: actividades.datos ?? [], materiales: materiales.datos ?? [], estructuras: estructuras.datos ?? [],
    inventario: (inventario.datos ?? []).filter((t) => t.estado === 'RESERVADO' || t.estado === 'DISPONIBLE'),
  }), [actividades.datos, materiales.datos, estructuras.datos, inventario.datos]);

  if (!f) return <MensajeError error={error} />;
  if (mis.datos && !cuadrilla) return <MessageStrip design="Critical" hideCloseButton>Su usuario no pertenece a una cuadrilla.</MessageStrip>;

  const guardar = async (enviar: boolean) => {
    if (!cuadrilla) return;
    setOcupado(true);
    setError(null);
    const cuerpo: any = aCuerpo(f, cuadrilla.id);
    const pendientesFoto: { clave: string; campo: string; bucket?: string; lat?: number; lon?: number; precision?: number }[] =
      f.actividades.flatMap((a) => [...a.fotos, ...a.fotos_evento, ...a.fotos_retiro]).filter((x) => x.archivo_clave)
        .map((x) => ({ clave: x.archivo_clave!, campo: x.tipo, lat: x.lat, lon: x.lon, precision: x.precision }));
    try {
      // Firma del jefe de guardia: se sube como PNG; sin señal queda en el dispositivo junto con las fotos
      if (firma) {
        let firmaId: number | undefined;
        if (enLinea) {
          const fd = new FormData();
          fd.append('archivo', firma, 'firma.png');
          fd.append('bucket', 'documentos');
          firmaId = await api<{ id: number }>('/archivos', { formulario: fd }).then((x) => x.id).catch((e: ErrorApi) => {
            if (e.codigo !== 'sin_conexion') throw e;
            return undefined;
          });
        }
        if (firmaId) {
          cuerpo.firma_archivo_id = firmaId;
          setF({ ...f, firma_archivo_id: firmaId });
          setFirma(null);
        } else {
          const clave = uuid();
          await guardarFoto(clave, firma);
          cuerpo.firma_archivo_id = `foto:${clave}`;
          pendientesFoto.push({ clave, campo: 'FIRMA', bucket: 'documentos' });
        }
      }
      if (!enLinea || pendientesFoto.length) throw new ErrorApi(0, 'sin_conexion', 'Sin conexión');
      const r = id ? await put(`/reportes/${id}`, cuerpo) : await post('/reportes', cuerpo);
      if (enviar) await post(`/reportes/${r.id}/enviar`);
      await borrarBorrador(claveBorrador);
      aviso(enviar ? 'Reporte enviado al jefe' : 'Borrador guardado');
      nav(`/reportes/${r.id}`);
    } catch (e) {
      const err = e as ErrorApi;
      if (err.codigo === 'sin_conexion' && !id) {
        await encolar({
          id: f.client_uuid, tipo: 'REPORTE', descripcion: `Reporte diario ${f.fecha} (${f.actividades.length} actividades)`,
          ruta: '/reportes', cuerpo: { ...cuerpo, __enviar: enviar },
          fotos: pendientesFoto,
        });
        await borrarBorrador(claveBorrador);
        aviso('Guardado en el dispositivo. Se enviará al recuperar la señal.');
        nav('/reportes');
      } else {
        setError(err);
        if (err.codigo === 'validacion_reporte') setValidaciones(err.message.replace('No se puede enviar: ', '').split(' | '));
      }
    } finally {
      setOcupado(false);
    }
  };

  const persona = (k: 'jefe_guardia_id' | 'liniero1_id' | 'liniero2_id', etiqueta: string, req = false) => (
    <div className="campo"><Label required={req}>{etiqueta}</Label>
      <Select onChange={(e: any) => setF({ ...f, [k]: Number(e.detail.selectedOption.value) || undefined })}>
        <Option value="">— Ninguno —</Option>
        {integrantes.map((p) => <Option key={p.id} value={String(p.id)} selected={p.id === f[k]}>{p.nombres} ({p.cargo})</Option>)}
      </Select></div>
  );

  return (
    <DynamicPage
      titleArea={<DynamicPageTitle heading={<Title>{id ? 'Corregir reporte diario' : 'Reporte diario de actividades'}</Title>}
        subheading={<span>{cuadrilla ? `Cuadrilla ${cuadrilla.codigo} · vehículo ${cuadrilla.vehiculo_placa ?? '—'}` : ''}</span>} />}
      footerArea={<Bar design="FloatingFooter" endContent={<>
        <Button disabled={ocupado} onClick={() => guardar(false)}>Guardar borrador</Button>
        <Button design="Emphasized" disabled={ocupado || !f.jefe_guardia_id} onClick={() => guardar(true)}>Enviar al jefe</Button>
        <Button design="Transparent" onClick={async () => { await borrarBorrador(claveBorrador); nav('/reportes'); }}>Descartar cambios</Button>
      </>} />}>
      {!enLinea && <MessageStrip design="Information" hideCloseButton style={{ marginBottom: 8 }}>Sin señal: se guardará en el dispositivo con fotos y GPS.</MessageStrip>}
      {validaciones.length > 0 && (
        <MessageStrip design="Negative" hideCloseButton style={{ marginBottom: 8 }}>
          <b>Corrija antes de enviar:</b><ul style={{ margin: 0 }}>{validaciones.map((v) => <li key={v}>{v}</li>)}</ul>
        </MessageStrip>
      )}
      <MensajeError error={error && (error as ErrorApi).codigo !== 'validacion_reporte' ? error : null} />
      <Seccion titulo="Datos generales">
        <div className="formulario">
          <div className="campo"><Label required>Fecha</Label><Input type="Text" value={f.fecha} onInput={(e: any) => setF({ ...f, fecha: e.target.value })} placeholder="AAAA-MM-DD" /></div>
          <div className="campo"><Label>Hora de inicio de la jornada</Label><Input value={f.hora_inicio} onInput={(e: any) => setF({ ...f, hora_inicio: e.target.value })} /></div>
          <div className="campo"><Label>Hora de fin de la jornada</Label><Input value={f.hora_fin} onInput={(e: any) => setF({ ...f, hora_fin: e.target.value })} /></div>
          {persona('jefe_guardia_id', 'Jefe de guardia', true)}
          {persona('liniero1_id', 'Liniero 1 / conductor')}
          {persona('liniero2_id', 'Liniero 2')}
        </div>
        <Label style={{ marginTop: 8, display: 'block' }}>Cada integrante confirmará su participación desde su propio usuario.</Label>
      </Seccion>
      <Seccion titulo="Firma del jefe de guardia">
        {f.firma_archivo_id && !firma && <MessageStrip hideCloseButton design="Positive" style={{ marginBottom: 6 }}>Firma registrada. Si firma de nuevo, se reemplaza.</MessageStrip>}
        <Firma alCambiar={setFirma} />
      </Seccion>
      {f.actividades.map((a, i) => (
        <EditorActividad key={a.clave} a={a} i={i} catalogos={catalogos} ots={mis.datos?.ots ?? []}
          cambiar={(n) => setF({ ...f, actividades: f.actividades.map((x) => (x.clave === a.clave ? n : x)) })}
          quitar={() => setF({ ...f, actividades: f.actividades.filter((x) => x.clave !== a.clave) })} />
      ))}
      <Button icon="add" style={{ margin: '1rem 0 4rem' }} onClick={() => setF({ ...f, actividades: [...f.actividades, nuevaActividad()] })}>Agregar actividad</Button>
    </DynamicPage>
  );
}
