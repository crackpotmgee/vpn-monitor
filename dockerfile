FROM python:3.10-slim-buster

# Set default environment variables
ENV INTERVAL=60
ENV OPEN_VPN_CONFIG_PATH=/vpn/client.ovpn
ENV ZERO_TIME_IN_MINUTES=5
ENV TRANSMISSION_URL=http://localhost:9091

# Create a Python virtual environment
RUN pip3 install -U pip
RUN pip3 install virtualenv
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Install Python packages using requirements.txt
COPY requirements.txt .

# Install requirements
RUN pip install -r requirements.txt

# Copy our monitor script into the image
COPY entrypoint.py /entrypoint.py
#COPY monitor.py /monitor.py
#COPY checkTransmission.py /checkTransmission.py

# Set working directory
WORKDIR /app

# Run the script by default
CMD ["python","/entrypoint.py"]
