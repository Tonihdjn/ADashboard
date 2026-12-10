import pandas as pd 
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
import prepro
import ollama
import joblib 
from darts import TimeSeries
from darts.models import NBEATSModel
from darts.dataprocessing.transformers import Scaler
from darts.utils.timeseries_generation import datetime_attribute_timeseries
from darts.utils.timeseries_generation import holidays_timeseries
from darts.metrics import mape
from genbi.ui import render_page as render_genbi

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

st.set_page_config(layout="wide", page_title="Dashboard Group 15", page_icon="📊")
st.title("Adashboard By Group 15")

#Fungsi read data 
def load_data (path : str):
    data = pd.read_csv(path)
    return data 
if "page" not in st.session_state:
    st.session_state.page = "upload"
if "df" not in st.session_state:
    st.session_state.df = None
if "column_mapping" not in st.session_state:
    st.session_state.column_mapping = {}

def render_nav():
    with st.sidebar:
        st.markdown("### Navigation")
        if st.session_state.df is not None:
            if st.button("📊 Dashboard", use_container_width=True, key="nav_dashboard"):
                st.session_state.page = "Dashboard"
                st.rerun()
        else:
            st.caption("The dashboard needs a CSV.")
        if st.button("✨ Gen BI", use_container_width=True, key="nav_genbi"):
            if st.session_state.page == "Dashboard" and st.session_state.df is not None:
                st.session_state.genbi_source = "CSV upload"
            st.session_state.page = "genbi"
            st.rerun()
        if st.button("📤 Upload again", use_container_width=True, key="nav_upload"):
            st.session_state.page = "upload"
            st.session_state.df = None
            st.session_state.genbi_source = "CSV upload"
            st.session_state.genbi_spec = None
            st.session_state.genbi_schema = None
            st.session_state.genbi_schema_key = None
            st.rerun()

#drop page
if st.session_state.page == "upload":
    with st.sidebar:
        st.markdown("### Navigation")
        if st.button("✨ Gen BI (OpenSearch)", use_container_width=True, key="upload_genbi"):
            st.session_state.genbi_source = "OpenSearch"
            st.session_state.page = "genbi"
            st.rerun()
    #Drag and drop Feature
    uppath = st.file_uploader("Drop your file please")
    if uppath is None:  
        st.stop()
    st.session_state.df = load_data(uppath)
    if st.session_state.df is not None:
        with st.expander("Data Preview"):  
            st.dataframe(st.session_state.df)
            st.write(st.session_state.df.dtypes)
        standard_columns = ['Tanggal & Waktu', 'ID Struk', 'Tipe Penjualan', 'Nama Pelanggan','Nama Produk', 'Kategori', 'Jumlah Produk', 'Harga Produk', 'Metode Pembayaran']
        submitted_columns = st.session_state.df.columns.tolist()
        #standrazize colum name 
        if set(submitted_columns) == set(standard_columns):
            st.success("✅ Column names match the standard.")
        else:
            st.warning("⚠️ Column names do not match the standard!")
            for i, col in enumerate(standard_columns):
                default_value = st.session_state.column_mapping.get(col, None)  # Ambil nilai sebelumnya jika ada
                st.session_state.column_mapping[col] = st.selectbox(
                    f"Select column for '{col}'", submitted_columns, index=submitted_columns.index(default_value) if default_value in submitted_columns else 0, key=f"col_{i}"
                )
            if st.button("Change"):
                st.session_state.df = prepro.fix_column_name(st.session_state.df, st.session_state.column_mapping)
    if st.button("Continue"):
        st.session_state.page = "Dashboard"
        st.session_state.df=prepro.clean_data(st.session_state.df)
        st.rerun()
elif st.session_state.page == "Dashboard":
    render_nav()
    salesVsTime = prepro.prep_sales(st.session_state.df)
    groupByCustomer = prepro.prep_customer(st.session_state.df)
    groupByHour = prepro.prep_grouphour(st.session_state.df)
    groupByProduct = prepro.prep_groupProduct(st.session_state.df)
    groupByKategori = prepro.prep_groupKategori(st.session_state.df)
    #Sales Dashboard
    with st.container():
        col1, col2, col3 = st.columns([1, 1, 1])
        with col1:
                fig = go.Figure()
                fig.add_trace(go.Indicator(
                    mode="number+delta",
                    value=salesVsTime['nominal_transaksi'].mean(),
                    title={"text": "Average Daily Income"},
                    delta={"reference": salesVsTime['nominal_transaksi'].mean() - (salesVsTime["nominal_transaksi"].iloc[-1] - salesVsTime["nominal_transaksi"].iloc[-2]), "relative": False, "increasing": {"color": "green"}, "decreasing": {"color": "red"}},
                    number={"font": {"size": 60, "color": "#1F2A44"}}
                ))
                fig.update_layout(
                    width=400,  
                    height=150  
                )
                st.plotly_chart(fig, use_container_width=True)
        with col2:
                fig = go.Figure()
                fig.add_trace(go.Indicator(
                    mode="number+delta",
                    value=salesVsTime['banyak_produk'].mean(),
                    title={"text": "Average Daily Products"},
                    delta={"reference": salesVsTime['banyak_produk'].mean() - (salesVsTime["banyak_produk"].iloc[-1] - salesVsTime["banyak_produk"].iloc[-2]), "relative": False, "increasing": {"color": "green"}, "decreasing": {"color": "red"}},
                    number={"font": {"size": 60, "color": "#1F2A44"}}
                ))
                fig.update_layout(
                    width=400,  
                    height=150  
                )
                st.plotly_chart(fig, use_container_width=True)
        with col3:
                fig = go.Figure()
                fig.add_trace(go.Indicator(
                    mode="number+delta",
                    value=salesVsTime['banyak_transaksi'].mean(),
                    title={"text": "Average Daily Transactions"},
                    delta={"reference": salesVsTime['banyak_transaksi'].mean() - (salesVsTime["banyak_transaksi"].iloc[-1] - salesVsTime["banyak_transaksi"].iloc[-2]), "relative": False, "increasing": {"color": "green"}, "decreasing": {"color": "red"}},
                    number={"font": {"size": 60, "color": "#1F2A44"}}
                ))
                fig.update_layout(
                    width=400,  
                    height=150  
                )
                st.plotly_chart(fig, use_container_width=True)
        with st.container():
            col1, col2= st.columns(2)
            with col1:
                fig = px.line(salesVsTime, x="Tanggal & Waktu", y="banyak_transaksi", title="Transactions Over Time")
                st.plotly_chart(fig, use_container_width=True)

            with col2:
                fig = px.line(groupByHour, x="Jam", y="Jumlah_produk", title="Average Products Ordered Across the Day")
                st.plotly_chart(fig, use_container_width=True)                
        with st.container():
            col1, col2 = st.columns(2)
            with col1:
                fig = px.line(salesVsTime, x="Tanggal & Waktu", y="banyak_jenis_produk", title="Product Variety Over Time")
                st.plotly_chart(fig)
            with col2:
                 loaded_model = NBEATSModel.load("forecasting_model20.pth")
                 loaded_scaler = joblib.load("scaler.save")
                 forecast_loaded_scaled = loaded_model.predict(n=7)
                 forecast_loaded_actual = loaded_scaler.inverse_transform(forecast_loaded_scaled)
                 forecast_loaded_values = forecast_loaded_actual.univariate_values()
                 forecast_loaded_dates = forecast_loaded_actual.time_index
                 fig = go.Figure()
                 fig.add_trace(go.Scatter(
                      x=salesVsTime['Tanggal & Waktu'],
                      y=salesVsTime['nominal_transaksi'],
                      mode='lines',
                      name='actual',
                      line=dict(color='blue')
                      ))
                 fig.add_trace(go.Scatter(
                      x=forecast_loaded_dates,
                      y=forecast_loaded_values,
                      mode='lines',
                      name='Forecast',
                      line=dict(color='red', dash='dash')
                      ))
                 fig.update_layout(
                      title='7-Day Sales Forecast',
                      xaxis_title='Date',
                      yaxis_title='Total Sales'
                      )
                 st.plotly_chart(fig)
    #Product Dashboard             
    with st.container() : 
        col21, col22 = st.columns(2)
        with col21 :    
            top_5 = groupByProduct.nlargest(8, "Jumlah_produk")
            other_total = groupByProduct.loc[~groupByProduct["Nama Produk"].isin(top_5["Nama Produk"]), "Jumlah_produk"].sum()
            other_row = pd.DataFrame([{"Nama Produk": "Other", "Jumlah_produk": other_total}])
            top_5 = pd.concat([top_5, other_row], ignore_index=True)
            fig = px.pie(top_5, names="Nama Produk", values="Jumlah_produk", hole=0.4, title="Product Donut Chart")
            st.plotly_chart(fig)
        with col22 : 
            fig = px.line(st.session_state.df, x="Tanggal & Waktu", y="Jumlah Produk", color="Kategori", title="Line Chart by Category")
            st.plotly_chart(fig)
        col31, col32 = st.columns(2)
        with col31 :
            fig = px.bar(groupByKategori, x="Kategori", y="Total_omset", title="Bar Plot by Category", color="Kategori")
            st.plotly_chart(fig)
        with col32 : 
            fig = px.scatter(st.session_state.df, x="Jumlah Produk", y="Harga Produk", color="Kategori", title="Scatter Plot by Category", size_max=10, symbol="Kategori")
            st.plotly_chart(fig)
    #customer segmentation dashboard
    groupByCustomer = prepro.customer_segmentation(groupByCustomer)
    with st.container() :     
        valueCCount= groupByCustomer["cluster"].value_counts().reset_index()
        valueCCount.columns = ["cluster", "count"]
        fig = px.bar(valueCCount, x="cluster", y="count", color="cluster", title="Bar Chart of Products per Category")
        fig.update_layout(
                    width=800,  
                    height=400  
        )
        st.plotly_chart(fig)
        optionCluster = ["All"] + groupByCustomer["cluster"].unique().tolist()
        option1 = st.selectbox("What cluster ?", optionCluster)
        if option1 == "All" :
            clusteringmask = groupByCustomer.copy()
        else :
            clusteringmask = groupByCustomer[groupByCustomer["cluster"] == option1].copy().reset_index()    
        col1, col2, col3, col4 = st.columns([1, 1, 1, 1])
        with col1:    
                fig = go.Figure()
                fig.add_trace(go.Indicator(
                    mode="number",
                    value=clusteringmask['totSpen'].mean(),
                    title={"text": "Average Customer Spend"},
                    number={"font": {"size": 60, "color": "#1F2A44"}}
                ))
                fig.update_layout(
                    width=400,  
                    height=150  
                )
                st.plotly_chart(fig, use_container_width=True)
        with col2:
                fig = go.Figure()
                fig.add_trace(go.Indicator(
                    mode="number",
                    value=clusteringmask['totJum'].mean(),
                    title={"text": "Average Number of Products"},
                    number={"font": {"size": 60, "color": "#1F2A44"}}
                ))
                fig.update_layout(
                    width=400,  
                    height=150  
                )
                st.plotly_chart(fig, use_container_width=True)
        with col3:
                fig = go.Figure()
                fig.add_trace(go.Indicator(
                    mode="number",
                    value=clusteringmask['totJenPro'].mean(),
                    title={"text": "Average Number of Product Types"},
                    number={"font": {"size": 60, "color": "#1F2A44"}}
                ))
                fig.update_layout(
                    width=400,  
                    height=150  
                )
                st.plotly_chart(fig, use_container_width=True)
        with col4:
                fig = go.Figure()
                fig.add_trace(go.Indicator(
                    mode="number",
                    value=clusteringmask['totKat'].mean(),
                    title={"text": "Average Number of Categories per Order"},
                    number={"font": {"size": 60, "color": "#1F2A44"}}
                ))
                fig.update_layout(
                    width=400,  
                    height=150  
                )
                st.plotly_chart(fig, use_container_width=True)
    with st.container(): 
        st.title("🤖 Simple Chatbot with Adashboard")
        client = ollama.Client()
        model  = "granite3-dense:2b"

        if "messages" not in st.session_state:
            st.session_state["messages"] = [{"role": "assistant", "content": "Hi! How can I help you today?"}]
        for msg in st.session_state.messages:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])
        user_input = st.chat_input("Type your message...")
        if user_input:
            st.session_state.messages.append({"role": "user", "content": user_input})
            with st.chat_message("user"):
                st.markdown(user_input)
            with st.chat_message("assistant"):
                with st.spinner("Thinking..."):
                    response = client.generate(model=model, prompt=(user_input))
                    st.markdown(response.response)
            st.session_state.messages.append({"role": "assistant", "content": response.response})
elif st.session_state.page == "genbi":
    render_nav()
    render_genbi(st.session_state.df)

