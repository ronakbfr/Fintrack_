// Python calculates the amounts. This file only draws the two charts.
const data = JSON.parse(document.getElementById('chart-data').textContent);
const rupees = value => new Intl.NumberFormat('en-IN', {style: 'currency', currency: 'INR'}).format(value / 100);
const tooltip = {callbacks: {label: item => `${item.label}: ${rupees(item.raw)}`}};
new Chart(document.getElementById('pie-chart'), {
  type: 'pie',
  data: {labels: data.categories, datasets: [{data: data.amounts, backgroundColor: ['#226b58','#7ca98b','#d1b887','#8ca8ad','#b7c3a0','#bc9582','#688a78','#d8cdba','#a9b8c9'], borderColor: '#fff', borderWidth: 3}]},
  options: {responsive: true, maintainAspectRatio: false, plugins: {legend: {position: 'bottom'}, tooltip}}
});
new Chart(document.getElementById('line-chart'), {
  type: 'line',
  data: {labels: data.days, datasets: [{label: 'Daily spending', data: data.daily, borderColor: '#226b58', backgroundColor: '#edf4f0', pointRadius: 2, borderWidth: 2, tension: 0.2}]},
  options: {responsive: true, maintainAspectRatio: false, plugins: {legend: {display: false}, tooltip}, scales: {x: {title: {display: true, text: 'Day of month'}, ticks: {maxTicksLimit: 8}}, y: {beginAtZero: true, ticks: {callback: rupees}}}}
});
