import streamlit as st
import pandas as pd
import math
import requests
import folium
from folium import plugins
from streamlit_folium import st_folium

# Configuração inicial
st.set_page_config(page_title="Roteirizador Pro", layout="wide")

def calcular_haversine(lat1, lon1, lat2, lon2):
    try:
        R = 6371.0
        rad_lat1, rad_lon1 = math.radians(float(lat1)), math.radians(float(lon1))
        rad_lat2, rad_lon2 = math.radians(float(lat2)), math.radians(float(lon2))
        d_lat = rad_lat2 - rad_lat1
        d_lon = rad_lon2 - rad_lon1
        a = math.sin(d_lat / 2)**2 + math.cos(rad_lat1) * math.cos(rad_lat2) * math.sin(d_lon / 2)**2
        return R * (2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)))
    except:
        return 0.0

def buscar_rota_real_osrm(pontos_grupo, dest_lat, dest_lon):
    try:
        coordenadas = ";".join([f"{p['log']},{p['lat']}" for p in pontos_grupo])
        coordenadas += f";{dest_lon},{dest_lat}"
        url = f"https://router.project-osrm.org/route/v1/driving/{coordenadas}?overview=full&geometries=geojson"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if "routes" in data and len(data["routes"]) > 0:
                rota = data["routes"][0]
                return rota["distance"]/1000, rota["duration"]/60, rota["geometry"]["coordinates"]
    except Exception as e:
        st.sidebar.error(f"Erro OSRM: {e}")
    return None, None, None

def gerar_link_google_maps(pontos, d_lat, d_log):
    # Base URL para Google Maps Navigation
    base_url = "https://www.google.com/maps/dir/"
    # Adiciona os pontos de coleta
    caminho = "/".join([f"{p['lat']},{p['log']}" for p in pontos])
    # Adiciona o destino final
    return f"{base_url}{caminho}/{d_lat},{d_log}"

def otimizar_rotas(mobilizadores, d_lat, d_log, limite):
    lista_grupos = []
    trabalho = [m.copy() for m in mobilizadores]
    for m in trabalho: m['processado'] = False
    
    while any(not m['processado'] for m in trabalho):
        semente = None
        max_d = -1
        for m in trabalho:
            if not m['processado']:
                d = calcular_haversine(m['lat'], m['log'], d_lat, d_log)
                if d > max_d:
                    max_d = d
                    semente = m
        if not semente: break
        
        semente['processado'] = True
        grupo_atual = [semente]
        
        for _ in range(int(limite) - 1):
            vizinho = None
            min_d = float('inf')
            for m in trabalho:
                if not m['processado']:
                    d = calcular_haversine(semente['lat'], semente['log'], m['lat'], m['log'])
                    if d < min_d:
                        min_d = d
                        vizinho = m
            if vizinho:
                vizinho['processado'] = True
                grupo_atual.append(vizinho)
        
        # Ordenar: O mais longe do destino primeiro (ponto de partida) até o mais perto
        grupo_atual.sort(key=lambda x: calcular_haversine(x['lat'], x['log'], d_lat, d_log), reverse=True)
        lista_grupos.append(grupo_atual)
    return lista_grupos

st.title("🚀 Roteirizador Inteligente Pro")

if 'resultado_grupos' not in st.session_state:
    st.session_state.resultado_grupos = None

col_config, col_mapa = st.columns([1, 2])

with col_config:
    st.header("1. Dados")
    up = st.file_uploader("Planilha (CSV/XLSX)", type=["csv", "xlsx"])
    
    if up:
        try:
            df = pd.read_csv(up) if up.name.endswith('.csv') else pd.read_excel(up)
            df.columns = [c.lower().strip() for c in df.columns]
            
            c_lat = next((c for c in df.columns if 'lat' in c), None)
            c_log = next((c for c in df.columns if 'log' in c or 'lon' in c), None)
            c_nome = next((c for c in df.columns if 'nome' in c or 'mobil' in c), None)
            
            if c_lat and c_log:
                df = df.dropna(subset=[c_lat, c_log])
                lista = []
                for i, r in df.iterrows():
                    try:
                        lat_raw = str(r[c_lat]).replace(',','.')
                        log_raw = str(r[c_log]).replace(',','.')
                        lat, log = float(lat_raw), float(log_raw)
                        if lat != 0:
                            lista.append({"nome": str(r[c_nome]) if c_nome else f"Ref {i}", "lat": lat, "log": log})
                    except: continue
                
                st.success(f"{len(lista)} registros carregados")
                
                st.header("2. Configuração")
                d_lat = st.number_input("Lat Destino", value=-19.9167, format="%.4f")
                d_log = st.number_input("Log Destino", value=-43.9337, format="%.4f")
                limite = st.slider("Pessoas por carro", 1, 10, 4)
                
                nomes = [m['nome'] for m in lista]
                sel = st.multiselect("Selecionar Ativos", nomes, default=nomes)
                
                if st.button("Calcular Rotas", type="primary"):
                    ativos = [m for m in lista if m['nome'] in sel]
                    if ativos:
                        st.session_state.resultado_grupos = otimizar_rotas(ativos, d_lat, d_log, limite)
                        st.session_state.d_lat = d_lat
                        st.session_state.d_log = d_log
            else:
                st.error("Colunas de coordenadas não encontradas.")
        except Exception as e:
            st.error(f"Erro: {e}")

with col_mapa:
    if st.session_state.resultado_grupos:
        grupos = st.session_state.resultado_grupos
        
        # --- EXPORTAÇÃO GERAL ---
        st.header("📦 Exportar Resultados")
        dados_exp = []
        for i, g in enumerate(grupos):
            link = gerar_link_google_maps(g, st.session_state.d_lat, st.session_state.d_log)
            itinerario = " -> ".join([f"({idx+1}) {m['nome']}" for idx, m in enumerate(g)])
            dados_exp.append({
                "Grupo": f"Grupo {i+1}",
                "Qtd Pessoas": len(g),
                "Ordem de Coleta": itinerario,
                "Link Google Maps": link
            })
        
        df_exp = pd.DataFrame(dados_exp)
        csv = df_exp.to_csv(index=False).encode('utf-8-sig')
        st.download_button("💾 Baixar Planilha de Rotas (CSV)", csv, "rotas_logistica.csv", "text/csv")
        
        st.divider()
        
        # --- VISUALIZAÇÃO DE MAPA ---
        idx = st.selectbox("Visualizar Detalhes do Grupo:", range(len(grupos)), format_func=lambda x: f"Grupo {x+1}")
        grupo = grupos[idx]
        
        dist, tempo, geo = buscar_rota_real_osrm(grupo, st.session_state.d_lat, st.session_state.d_log)
        link_maps = gerar_link_google_maps(grupo, st.session_state.d_lat, st.session_state.d_log)
        
        st.markdown(f"🔗 [Abrir este trajeto no Google Maps]({link_maps})")
        
        c1, c2, c3 = st.columns(3)
        c1.metric("Pessoas", len(grupo))
        c2.metric("Distância", f"{dist:.2f} km" if dist else "---")
        c3.metric("Tempo Est.", f"{tempo:.0f} min" if tempo else "---")
        
        m = folium.Map(location=[grupo[0]['lat'], grupo[0]['log']], zoom_start=13)
        if geo:
            folium.PolyLine([[p[1], p[0]] for p in geo], color="blue", weight=5, opacity=0.7).add_to(m)
        
        # Marcadores Numerados
        for i, p in enumerate(grupo):
            # Criar um ícone com número usando DivIcon
            folium.Marker(
                [p['lat'], p['log']], 
                popup=f"Ordem {i+1}: {p['nome']}",
                icon=plugins.BeautifyIcon(
                    icon_shape='marker', 
                    number=str(i+1), 
                    border_color='blue', 
                    background_color='#FFF',
                    text_color='blue'
                ) if 'folium.plugins' in globals() else None
            ).add_to(m)
            
            # Fallback se BeautifyIcon falhar: marcador padrão com número no popup
            if not hasattr(folium, 'plugins'):
                folium.Marker(
                    [p['lat'], p['log']], 
                    popup=f"{i+1} - {p['nome']}",
                    icon=folium.Icon(color='blue', icon='info-sign')
                ).add_to(m)

        folium.Marker(
            [st.session_state.d_lat, st.session_state.d_log], 
            popup="DESTINO FINAL", 
            icon=folium.Icon(color='red', icon='flag')
        ).add_to(m)
        
        st_folium(m, width=700, height=500, key=f"mapa_{idx}")
    else:
        st.info("Aguardando configuração para gerar o mapa.")
